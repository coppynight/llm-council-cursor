"""3-stage LLM Council orchestration."""

from typing import List, Dict, Any, Tuple, Optional

from . import discussants as discussants_store
from .cursor_agent import query_discussants_parallel, query_model


# -----------------------------------------------------------------------------
# Discussant resolution
# -----------------------------------------------------------------------------

# Hard fallback if the user disabled or deleted every discussant in a role.
# Keeps the app usable even when the store is in a degenerate state.
_FALLBACK_COUNCIL = [{
    "id": "fallback-composer",
    "name": "Composer 2.5 (fallback)",
    "role": "council",
    "model": "composer-2.5-fast",
    "description": "",
    "mode": "ask",
    "timeout": 120,
    "enabled": True,
    "env_vars": {},
}]
_FALLBACK_CHAIRMAN = {
    "id": "fallback-chairman",
    "name": "Chairman (fallback)",
    "role": "chairman",
    "model": "composer-2.5-fast",
    "description": "Synthesize the council's responses into one final answer.",
    "mode": "ask",
    "timeout": 180,
    "enabled": True,
    "env_vars": {},
}
_FALLBACK_TITLE = {
    "id": "fallback-title",
    "name": "Title (fallback)",
    "role": "title",
    "model": "composer-2.5-fast",
    "description": "",
    "mode": "ask",
    "timeout": 60,
    "enabled": True,
    "env_vars": {},
}


def _council_members() -> List[Dict[str, Any]]:
    enabled = discussants_store.list_enabled_by_role("council")
    return enabled if enabled else _FALLBACK_COUNCIL


def _chairman() -> Dict[str, Any]:
    enabled = discussants_store.list_enabled_by_role("chairman")
    return enabled[0] if enabled else _FALLBACK_CHAIRMAN


def _title_generator() -> Dict[str, Any]:
    enabled = discussants_store.list_enabled_by_role("title")
    return enabled[0] if enabled else _FALLBACK_TITLE


def _display_name(d: Dict[str, Any]) -> str:
    """Single key used everywhere in stage outputs and ranking maps.

    We use `name` (the user-facing label) rather than the model id because
    two discussants are allowed to share the same model id but must have
    distinct names. The frontend already renders this as bold text.
    """
    return d.get("name") or d.get("model") or d.get("id") or "Unknown"


# -----------------------------------------------------------------------------
# Stage 1
# -----------------------------------------------------------------------------

async def stage1_collect_responses(user_query: str) -> List[Dict[str, Any]]:
    """Collect individual responses from every enabled council member."""
    members = _council_members()
    messages = [{"role": "user", "content": user_query}]

    pairs = await query_discussants_parallel(members, messages)

    stage1_results: List[Dict[str, Any]] = []
    for pair in pairs:
        d = pair["discussant"]
        resp = pair["response"]
        if resp is None:
            continue
        stage1_results.append({
            "model": _display_name(d),
            "model_id": d.get("model"),
            "discussant_id": d.get("id"),
            "response": resp.get("content", ""),
        })

    return stage1_results


# -----------------------------------------------------------------------------
# Stage 2
# -----------------------------------------------------------------------------

async def stage2_collect_rankings(
    user_query: str,
    stage1_results: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    """Each enabled council member reviews + ranks the anonymized responses."""
    members = _council_members()

    labels = [chr(65 + i) for i in range(len(stage1_results))]

    label_to_model: Dict[str, str] = {
        f"Response {label}": result["model"]
        for label, result in zip(labels, stage1_results)
    }

    responses_text = "\n\n".join([
        f"Response {label}:\n{result['response']}"
        for label, result in zip(labels, stage1_results)
    ])

    ranking_prompt = f"""You are evaluating different responses to the following question:

Question: {user_query}

Here are the responses from different models (anonymized):

{responses_text}

Your task:
1. First, evaluate each response individually. For each response, explain what it does well and what it does poorly.
2. Then, at the very end of your response, provide a final ranking.

IMPORTANT: Your final ranking MUST be formatted EXACTLY as follows:
- Start with the line "FINAL RANKING:" (all caps, with colon)
- Then list the responses from best to worst as a numbered list
- Each line should be: number, period, space, then ONLY the response label (e.g., "1. Response A")
- Do not add any other text or explanations in the ranking section

Example of the correct format for your ENTIRE response:

Response A provides good detail on X but misses Y...
Response B is accurate but lacks depth on Z...
Response C offers the most comprehensive answer...

FINAL RANKING:
1. Response C
2. Response A
3. Response B

Now provide your evaluation and ranking:"""

    messages = [{"role": "user", "content": ranking_prompt}]
    pairs = await query_discussants_parallel(members, messages)

    stage2_results: List[Dict[str, Any]] = []
    for pair in pairs:
        d = pair["discussant"]
        resp = pair["response"]
        if resp is None:
            continue
        full_text = resp.get("content", "")
        parsed = parse_ranking_from_text(full_text)
        stage2_results.append({
            "model": _display_name(d),
            "model_id": d.get("model"),
            "discussant_id": d.get("id"),
            "ranking": full_text,
            "parsed_ranking": parsed,
        })

    return stage2_results, label_to_model


# -----------------------------------------------------------------------------
# Stage 3
# -----------------------------------------------------------------------------

async def stage3_synthesize_final(
    user_query: str,
    stage1_results: List[Dict[str, Any]],
    stage2_results: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Chairman synthesizes the final answer from Stage 1 + Stage 2 inputs."""
    chairman = _chairman()

    stage1_text = "\n\n".join([
        f"Model: {r['model']}\nResponse: {r['response']}"
        for r in stage1_results
    ])
    stage2_text = "\n\n".join([
        f"Model: {r['model']}\nRanking: {r['ranking']}"
        for r in stage2_results
    ])

    chairman_prompt = f"""You are the Chairman of an LLM Council. Multiple AI models have provided responses to a user's question, and then ranked each other's responses.

Original Question: {user_query}

STAGE 1 - Individual Responses:
{stage1_text}

STAGE 2 - Peer Rankings:
{stage2_text}

Your task as Chairman is to synthesize all of this information into a single, comprehensive, accurate answer to the user's original question. Consider:
- The individual responses and their insights
- The peer rankings and what they reveal about response quality
- Any patterns of agreement or disagreement

Provide a clear, well-reasoned final answer that represents the council's collective wisdom:"""

    messages = [{"role": "user", "content": chairman_prompt}]

    response = await query_model(
        model=chairman.get("model", ""),
        messages=messages,
        timeout=float(chairman.get("timeout", 240)),
        mode=chairman.get("mode", "ask"),
        env_vars=chairman.get("env_vars") or {},
        system=chairman.get("description") or None,
    )

    if response is None:
        return {
            "model": _display_name(chairman),
            "model_id": chairman.get("model"),
            "discussant_id": chairman.get("id"),
            "response": "Error: Unable to generate final synthesis.",
        }

    return {
        "model": _display_name(chairman),
        "model_id": chairman.get("model"),
        "discussant_id": chairman.get("id"),
        "response": response.get("content", ""),
    }


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------

def parse_ranking_from_text(ranking_text: str) -> List[str]:
    """Parse the FINAL RANKING section from the model's response."""
    import re

    if "FINAL RANKING:" in ranking_text:
        parts = ranking_text.split("FINAL RANKING:")
        if len(parts) >= 2:
            ranking_section = parts[1]
            numbered_matches = re.findall(r'\d+\.\s*Response [A-Z]', ranking_section)
            if numbered_matches:
                return [re.search(r'Response [A-Z]', m).group() for m in numbered_matches]
            matches = re.findall(r'Response [A-Z]', ranking_section)
            return matches

    matches = re.findall(r'Response [A-Z]', ranking_text)
    return matches


def calculate_aggregate_rankings(
    stage2_results: List[Dict[str, Any]],
    label_to_model: Dict[str, str],
) -> List[Dict[str, Any]]:
    """Average each model's rank position across all peer evaluations."""
    from collections import defaultdict

    model_positions = defaultdict(list)

    for ranking in stage2_results:
        parsed_ranking = parse_ranking_from_text(ranking["ranking"])
        for position, label in enumerate(parsed_ranking, start=1):
            if label in label_to_model:
                model_name = label_to_model[label]
                model_positions[model_name].append(position)

    aggregate = []
    for model, positions in model_positions.items():
        if positions:
            avg_rank = sum(positions) / len(positions)
            aggregate.append({
                "model": model,
                "average_rank": round(avg_rank, 2),
                "rankings_count": len(positions),
            })

    aggregate.sort(key=lambda x: x["average_rank"])
    return aggregate


async def generate_conversation_title(user_query: str) -> str:
    """Use the title discussant to generate a 3-5 word conversation title."""
    title_d = _title_generator()

    title_prompt = f"""Write a very short title (3-5 words maximum) that summarizes the question below.

Rules:
- Output ONLY the title text, nothing else
- No quotes, no punctuation, no markdown formatting (no **bold**, no prefixes like "Title:")
- Use the same language as the question

Question: {user_query}"""

    response = await query_model(
        model=title_d.get("model", ""),
        messages=[{"role": "user", "content": title_prompt}],
        timeout=float(title_d.get("timeout", 60)),
        mode=title_d.get("mode", "ask"),
        env_vars=title_d.get("env_vars") or {},
        system=title_d.get("description") or None,
    )

    if response is None:
        return "New Conversation"

    title = response.get("content", "New Conversation").strip()

    import re
    title = re.sub(r'^\*\*([^*]+)\*\*\s*:?\s*', r'\1 ', title)
    title = re.sub(r'^(?:title|标题)\s*[:：]\s*', '', title, flags=re.IGNORECASE)
    title = title.strip().strip('"\'').strip()

    if len(title) > 50:
        title = title[:47] + "..."

    return title or "New Conversation"


async def run_full_council(user_query: str) -> Tuple[List, List, Dict, Dict]:
    """Run the complete 3-stage council process."""
    stage1_results = await stage1_collect_responses(user_query)

    if not stage1_results:
        return [], [], {
            "model": "error",
            "response": "All models failed to respond. Please try again.",
        }, {}

    stage2_results, label_to_model = await stage2_collect_rankings(user_query, stage1_results)
    aggregate_rankings = calculate_aggregate_rankings(stage2_results, label_to_model)
    stage3_result = await stage3_synthesize_final(user_query, stage1_results, stage2_results)

    metadata = {
        "label_to_model": label_to_model,
        "aggregate_rankings": aggregate_rankings,
    }

    return stage1_results, stage2_results, stage3_result, metadata
