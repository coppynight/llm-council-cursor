import { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import './DiscussantsModal.css';

const ROLE_TABS = [
  { id: 'council', label: 'Council', hint: 'Members who answer + peer-review' },
  { id: 'chairman', label: 'Chairman', hint: 'Synthesizes the final answer' },
  { id: 'title', label: 'Title', hint: 'Generates conversation titles' },
];

const MODE_OPTIONS = [
  { id: 'ask', label: 'Ask (read-only Q&A)' },
  { id: 'plan', label: 'Plan (planning mode)' },
  { id: 'default', label: 'Default (no mode flag)' },
];

const EMPTY_FORM = {
  id: null,
  name: '',
  role: 'council',
  model: '',
  description: '',
  mode: 'ask',
  timeout: 180,
  enabled: true,
  env_vars: [],
};

export default function DiscussantsModal({ open, onClose }) {
  const [activeTab, setActiveTab] = useState('council');
  const [discussants, setDiscussants] = useState([]);
  const [models, setModels] = useState([]);
  const [view, setView] = useState('list');
  const [form, setForm] = useState(EMPTY_FORM);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setView('list');
    setError(null);
    loadAll();
  }, [open]);

  const loadAll = async () => {
    try {
      const [d, m] = await Promise.all([api.listDiscussants(), api.listModels()]);
      setDiscussants(d);
      setModels(m);
    } catch (e) {
      setError(e.message);
    }
  };

  const filtered = useMemo(
    () => discussants.filter((d) => d.role === activeTab),
    [discussants, activeTab],
  );

  const startCreate = () => {
    setForm({
      ...EMPTY_FORM,
      role: activeTab,
      model: models[0] || '',
      timeout: activeTab === 'title' ? 60 : activeTab === 'chairman' ? 240 : 180,
    });
    setError(null);
    setView('form');
  };

  const startEdit = (d) => {
    setForm({
      id: d.id,
      name: d.name,
      role: d.role,
      model: d.model,
      description: d.description || '',
      mode: d.mode || 'ask',
      timeout: d.timeout ?? 180,
      enabled: !!d.enabled,
      env_vars: Object.entries(d.env_vars || {}).map(([key, value]) => ({ key, value })),
    });
    setError(null);
    setView('form');
  };

  const toggleEnabled = async (d) => {
    try {
      const updated = await api.updateDiscussant(d.id, { enabled: !d.enabled });
      setDiscussants((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
    } catch (e) {
      setError(e.message);
    }
  };

  const remove = async (d) => {
    if (!window.confirm(`Delete "${d.name}"? This cannot be undone.`)) return;
    try {
      await api.deleteDiscussant(d.id);
      setDiscussants((prev) => prev.filter((x) => x.id !== d.id));
    } catch (e) {
      setError(e.message);
    }
  };

  const submitForm = async (e) => {
    e.preventDefault();
    if (busy) return;
    if (!form.name.trim()) {
      setError('Name is required');
      return;
    }
    if (!form.model.trim()) {
      setError('Model is required');
      return;
    }
    setBusy(true);
    setError(null);

    const env_vars = {};
    for (const { key, value } of form.env_vars || []) {
      const k = (key || '').trim();
      if (k) env_vars[k] = value ?? '';
    }

    const payload = {
      name: form.name.trim(),
      role: form.role,
      model: form.model.trim(),
      description: form.description || '',
      mode: form.mode,
      timeout: Number(form.timeout) || 180,
      enabled: !!form.enabled,
      env_vars,
    };

    try {
      if (form.id) {
        const updated = await api.updateDiscussant(form.id, payload);
        setDiscussants((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      } else {
        const created = await api.createDiscussant(payload);
        setDiscussants((prev) => [...prev, created]);
      }
      setView('list');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  if (!open) return null;

  return (
    <div className="discussants-overlay" onClick={onClose}>
      <div className="discussants-modal" onClick={(e) => e.stopPropagation()}>
        <header className="discussants-header">
          <div>
            <h2>Discussants</h2>
            <p className="discussants-subtitle">
              Configure who participates in the 3-stage council. All run locally via
              the <code>cursor-agent</code> CLI.
            </p>
          </div>
          <button className="discussants-close" onClick={onClose} aria-label="Close">
            ×
          </button>
        </header>

        {view === 'list' && (
          <>
            <div className="discussants-tabs">
              {ROLE_TABS.map((t) => {
                const count = discussants.filter((d) => d.role === t.id).length;
                const enabled = discussants.filter((d) => d.role === t.id && d.enabled).length;
                return (
                  <button
                    key={t.id}
                    className={`discussants-tab ${activeTab === t.id ? 'active' : ''}`}
                    onClick={() => setActiveTab(t.id)}
                  >
                    <span className="discussants-tab-label">{t.label}</span>
                    <span className="discussants-tab-count">
                      {enabled}/{count}
                    </span>
                  </button>
                );
              })}
            </div>

            <p className="discussants-tab-hint">
              {ROLE_TABS.find((t) => t.id === activeTab)?.hint}
            </p>

            {error && <div className="discussants-error">{error}</div>}

            <div className="discussants-list">
              {filtered.length === 0 && (
                <div className="discussants-empty">
                  No {activeTab} discussants yet. Falls back to a default model on next run.
                </div>
              )}
              {filtered.map((d) => (
                <DiscussantCard
                  key={d.id}
                  discussant={d}
                  onToggle={() => toggleEnabled(d)}
                  onEdit={() => startEdit(d)}
                  onDelete={() => remove(d)}
                />
              ))}
            </div>

            <div className="discussants-footer">
              <button className="btn-secondary" onClick={onClose}>
                Close
              </button>
              <button className="btn-primary" onClick={startCreate}>
                + Add {ROLE_TABS.find((t) => t.id === activeTab)?.label}
              </button>
            </div>
          </>
        )}

        {view === 'form' && (
          <DiscussantForm
            form={form}
            setForm={setForm}
            models={models}
            error={error}
            busy={busy}
            isEdit={!!form.id}
            onSubmit={submitForm}
            onCancel={() => {
              setView('list');
              setError(null);
            }}
            onRefreshModels={async () => {
              try {
                const m = await api.listModels({ refresh: true });
                setModels(m);
              } catch (e) {
                setError(e.message);
              }
            }}
          />
        )}
      </div>
    </div>
  );
}

function DiscussantCard({ discussant, onToggle, onEdit, onDelete }) {
  const initials = (discussant.name || '?').slice(0, 2).toUpperCase();
  return (
    <div className={`discussant-card ${discussant.enabled ? '' : 'disabled'}`}>
      <div className="discussant-avatar">{initials}</div>
      <div className="discussant-info">
        <div className="discussant-name-row">
          <span className="discussant-name">{discussant.name}</span>
          <span className="discussant-model-badge">{discussant.model}</span>
        </div>
        <div className="discussant-meta">
          mode: <code>{discussant.mode}</code> · timeout: {discussant.timeout}s
          {discussant.description ? ` · "${truncate(discussant.description, 80)}"` : ''}
        </div>
      </div>
      <div className="discussant-actions">
        <label className="toggle">
          <input
            type="checkbox"
            checked={discussant.enabled}
            onChange={onToggle}
          />
          <span className="toggle-slider" />
        </label>
        <button className="icon-btn" onClick={onEdit} aria-label="Edit">
          Edit
        </button>
        <button className="icon-btn danger" onClick={onDelete} aria-label="Delete">
          Delete
        </button>
      </div>
    </div>
  );
}

function DiscussantForm({
  form,
  setForm,
  models,
  error,
  busy,
  isEdit,
  onSubmit,
  onCancel,
  onRefreshModels,
}) {
  const [advanced, setAdvanced] = useState((form.env_vars || []).length > 0);

  const update = (patch) => setForm((prev) => ({ ...prev, ...patch }));

  const updateEnv = (i, patch) => {
    const next = [...(form.env_vars || [])];
    next[i] = { ...next[i], ...patch };
    update({ env_vars: next });
  };

  return (
    <form className="discussants-form" onSubmit={onSubmit}>
      <h3 className="form-title">{isEdit ? 'Edit Discussant' : 'New Discussant'}</h3>

      {error && <div className="discussants-error">{error}</div>}

      <Field label="Name" required>
        <input
          type="text"
          value={form.name}
          onChange={(e) => update({ name: e.target.value })}
          placeholder="e.g. GPT-5.5 / Claude / Composer"
          autoFocus
        />
      </Field>

      <Field label="Role" required>
        <select value={form.role} onChange={(e) => update({ role: e.target.value })}>
          <option value="council">Council member</option>
          <option value="chairman">Chairman</option>
          <option value="title">Title generator</option>
        </select>
      </Field>

      <Field label="Model" required>
        <div className="select-with-action">
          <select
            value={form.model}
            onChange={(e) => update({ model: e.target.value })}
          >
            {!form.model && <option value="">Select a model...</option>}
            {models.length === 0 && form.model && (
              <option value={form.model}>{form.model}</option>
            )}
            {models.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn-link"
            onClick={onRefreshModels}
            title="Refetch cursor-agent --list-models"
          >
            ↻
          </button>
        </div>
        <p className="field-hint">{models.length} models available from cursor-agent</p>
      </Field>

      <Field
        label="Description"
        optional
        hint="Used as a system / role hint, prepended to the prompt. Keep it short."
      >
        <textarea
          value={form.description}
          onChange={(e) => update({ description: e.target.value })}
          maxLength={3000}
          rows={3}
          placeholder="Leave blank for a general-purpose model, or describe a role..."
        />
        <p className="field-hint right">{form.description.length}/3000</p>
      </Field>

      <div className="form-row">
        <Field label="Mode">
          <select value={form.mode} onChange={(e) => update({ mode: e.target.value })}>
            {MODE_OPTIONS.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
        </Field>

        <Field label="Timeout (seconds)">
          <input
            type="number"
            min={10}
            max={900}
            value={form.timeout}
            onChange={(e) => update({ timeout: e.target.value })}
          />
        </Field>
      </div>

      <Field label="">
        <label className="inline-toggle">
          <input
            type="checkbox"
            checked={form.enabled}
            onChange={(e) => update({ enabled: e.target.checked })}
          />
          <span>Enabled (participates in council runs)</span>
        </label>
      </Field>

      <button
        type="button"
        className="advanced-toggle"
        onClick={() => setAdvanced((v) => !v)}
      >
        {advanced ? '▼' : '▶'} Advanced
      </button>

      {advanced && (
        <div className="advanced-section">
          <Field
            label="Environment variables"
            optional
            hint="Injected into the cursor-agent subprocess env. Rarely needed."
          >
            <div className="env-list">
              {(form.env_vars || []).map((ev, i) => (
                <div key={i} className="env-row">
                  <input
                    type="text"
                    placeholder="KEY"
                    value={ev.key}
                    onChange={(e) => updateEnv(i, { key: e.target.value })}
                  />
                  <input
                    type="text"
                    placeholder="value"
                    value={ev.value}
                    onChange={(e) => updateEnv(i, { value: e.target.value })}
                  />
                  <button
                    type="button"
                    className="icon-btn danger"
                    onClick={() =>
                      update({
                        env_vars: form.env_vars.filter((_, idx) => idx !== i),
                      })
                    }
                    aria-label="Remove"
                  >
                    ×
                  </button>
                </div>
              ))}
              <button
                type="button"
                className="btn-link"
                onClick={() =>
                  update({ env_vars: [...(form.env_vars || []), { key: '', value: '' }] })
                }
              >
                + Add variable
              </button>
            </div>
          </Field>
        </div>
      )}

      <div className="discussants-footer">
        <button type="button" className="btn-secondary" onClick={onCancel} disabled={busy}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={busy}>
          {busy ? 'Saving...' : isEdit ? 'Save changes' : 'Create discussant'}
        </button>
      </div>
    </form>
  );
}

function Field({ label, required, optional, hint, children }) {
  return (
    <div className="form-field">
      {label && (
        <label className="field-label">
          {label}
          {required && <span className="required">*</span>}
          {optional && <span className="optional"> (optional)</span>}
        </label>
      )}
      {children}
      {hint && <p className="field-hint">{hint}</p>}
    </div>
  );
}

function truncate(s, n) {
  if (!s) return '';
  return s.length > n ? s.slice(0, n - 1) + '…' : s;
}
