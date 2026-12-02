import { useEffect, useState } from 'react'
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  CircleHelp,
  ClipboardCheck,
  Download,
  FileText,
  FileUp,
  FolderKanban,
  Gauge,
  LoaderCircle,
  Network,
  Pencil,
  Plus,
  Play,
  RefreshCw,
  SearchCheck,
  Sparkles,
  Settings2,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react'
import { api } from './services/api'
import { FinalReportsPage, ImprovementPage, TestCasesPage, TraceabilityPage } from './components/DeliverablePages.jsx'
import './App.css'

const navigation = [
  { label: 'Overview', icon: Gauge },
  { label: 'Projects', icon: FolderKanban },
  { label: 'Documents', icon: FileText },
  { label: 'Analysis', icon: SearchCheck },
  { label: 'Improve Requirements', icon: Sparkles },
  { label: 'Test Cases', icon: ClipboardCheck },
  { label: 'Traceability', icon: Network },
  { label: 'Final Reports', icon: Download },
]
const STORAGE_KEY = 'clearspec.lastProjectId'

function App() {
  const [activePage, setActivePage] = useState('Overview')
  const [health, setHealth] = useState({ state: 'loading', database: 'unknown', backend: 'unknown' })
  const [retryHealth, setRetryHealth] = useState(0)
  const [projects, setProjects] = useState([])
  const [projectsLoading, setProjectsLoading] = useState(true)
  const [projectsError, setProjectsError] = useState('')
  const [projectId, setProjectId] = useState(() => localStorage.getItem(STORAGE_KEY) || '')
  const [project, setProject] = useState(null)
  const [requirements, setRequirements] = useState([])
  const [workspaceLoading, setWorkspaceLoading] = useState(false)
  const [workspaceRetry, setWorkspaceRetry] = useState(0)
  const [workspaceError, setWorkspaceError] = useState('')
  const [notice, setNotice] = useState('')
  const [projectForm, setProjectForm] = useState(null)
  const [requirementForm, setRequirementForm] = useState(null)
  const [busy, setBusy] = useState(false)

  async function loadProjects(showLoading = true) {
    if (showLoading) {
      setProjectsLoading(true)
      setProjectsError('')
    }
    try {
      setProjects(await api.projects.list())
    } catch (error) {
      setProjectsError(error.message)
    } finally {
      setProjectsLoading(false)
    }
  }

  useEffect(() => {
    let active = true
    async function fetchProjects() {
      try {
        const records = await api.projects.list()
        if (active) setProjects(records)
      } catch (error) {
        if (active) setProjectsError(error.message)
      } finally {
        if (active) setProjectsLoading(false)
      }
    }
    fetchProjects()
    return () => { active = false }
  }, [])

  useEffect(() => {
    let active = true
    async function checkHealth() {
      try {
        const result = await api.health()
        if (active) {
          setHealth({
            state: result.service === 'available'
              ? result.database === 'connected' ? 'ready' : 'degraded'
              : 'unavailable',
            database: result.database || 'unavailable',
            backend: result.database_backend || 'unknown',
          })
        }
      } catch {
        if (active) setHealth({ state: 'offline', database: 'unknown', backend: 'unknown' })
      }
    }
    checkHealth()
    return () => { active = false }
  }, [retryHealth])

  useEffect(() => {
    let active = true
    if (!projectId) {
      return () => { active = false }
    }

    async function loadProject() {
      try {
        const [projectRecord, requirementRecords] = await Promise.all([
          api.projects.get(projectId),
          api.requirements.list(projectId),
        ])
        if (active) {
          setProject(projectRecord)
          setRequirements(requirementRecords)
        }
      } catch (error) {
        if (active) {
          setWorkspaceError(error.message)
          if (error.status === 404) {
            localStorage.removeItem(STORAGE_KEY)
            setProjectId('')
          }
        }
      } finally {
        if (active) setWorkspaceLoading(false)
      }
    }
    loadProject()
    return () => { active = false }
  }, [projectId, workspaceRetry])

  function openProject(id, page = 'Projects') {
    localStorage.setItem(STORAGE_KEY, id)
    setProjectId(id)
    setWorkspaceLoading(true)
    setWorkspaceError('')
    setProjectForm(null)
    setRequirementForm(null)
    setNotice('')
    setActivePage(page)
  }

  function closeProject() {
    localStorage.removeItem(STORAGE_KEY)
    setProjectId('')
    setWorkspaceLoading(false)
    setProject(null)
    setRequirements([])
    setRequirementForm(null)
    setNotice('')
  }

  async function saveProject(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const payload = { name: form.get('name'), description: form.get('description') }
    setBusy(true)
    setProjectsError('')
    try {
      if (projectForm?.id) {
        await api.projects.update(projectForm.id, payload)
        setNotice('Project details saved.')
      } else {
        const created = await api.projects.create(payload)
        setNotice('Project created.')
        await loadProjects()
        openProject(created.id)
        setBusy(false)
        return
      }
      setProjectForm(null)
      await loadProjects()
      if (projectForm?.id === projectId) {
        const refreshed = await api.projects.get(projectId)
        setProject(refreshed)
      }
    } catch (error) {
      setProjectsError(error.message)
    } finally {
      setBusy(false)
    }
  }

  async function deleteProject(record) {
    if (!window.confirm(`Delete “${record.name}” and its saved requirements and analysis records? This cannot be undone.`)) return
    setBusy(true)
    try {
      await api.projects.remove(record.id)
      if (record.id === projectId) closeProject()
      setNotice('Project deleted.')
      await loadProjects()
    } catch (error) {
      setProjectsError(error.message)
    } finally {
      setBusy(false)
    }
  }

  async function saveRequirement(event) {
    event.preventDefault()
    if (!projectId) return
    const form = new FormData(event.currentTarget)
    const sourcePage = form.get('source_page')
    const payload = {
      text: form.get('text'),
      requirement_key: form.get('requirement_key') || null,
      source_document: form.get('source_document') || null,
      source_page: sourcePage ? Number(sourcePage) : null,
      source_section: form.get('source_section') || null,
    }
    setBusy(true)
    setWorkspaceError('')
    try {
      if (requirementForm?.id) {
        await api.requirements.update(projectId, requirementForm.id, payload)
        setNotice('Requirement saved. The original source text is retained.')
      } else {
        await api.requirements.create(projectId, payload)
        setNotice('Requirement added.')
      }
      setRequirementForm(null)
      setRequirements(await api.requirements.list(projectId))
    } catch (error) {
      setWorkspaceError(error.message)
    } finally {
      setBusy(false)
    }
  }

  async function deleteRequirement(requirement) {
    if (!window.confirm('Delete this requirement and findings that refer to it? This cannot be undone.')) return
    setBusy(true)
    try {
      await api.requirements.remove(projectId, requirement.id)
      setRequirements(await api.requirements.list(projectId))
      setNotice('Requirement deleted.')
    } catch (error) {
      setWorkspaceError(error.message)
    } finally {
      setBusy(false)
    }
  }

  async function clearRequirements() {
    if (!projectId || requirements.length === 0) return
    const requirementCount = requirements.length
    const confirmed = window.confirm(
      `Clear all ${requirementCount} requirements in “${project?.name || 'this project'}”? Related findings and review decisions will also be deleted. Analysis run history will be kept. This cannot be undone.`,
    )
    if (!confirmed) return

    setBusy(true)
    setWorkspaceError('')
    try {
      const result = await api.requirements.clear(projectId)
      setRequirements([])
      setRequirementForm(null)
      setNotice(
        `Cleared ${result.deleted_count} requirement(s) and ${result.deleted_findings_count} related finding(s). Analysis history was kept.`,
      )
    } catch (error) {
      setWorkspaceError(error.message)
    } finally {
      setBusy(false)
    }
  }

  const healthIcon = health.state === 'ready'
    ? <CheckCircle2 aria-hidden="true" />
    : health.state === 'loading'
      ? <LoaderCircle className="spin" aria-hidden="true" />
      : <AlertCircle aria-hidden="true" />
  const currentLabel = project ? project.name : activePage

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <button className="brand" type="button" onClick={() => { closeProject(); setActivePage('Overview') }}>
          <span className="brand-mark"><ShieldCheck size={20} aria-hidden="true" /></span>
          <span className="brand-copy"><strong>ClearSpec</strong><small>Requirement quality</small></span>
        </button>
        <div className="sidebar-label">Workspace</div>
        <nav className="primary-nav" aria-label="Main navigation">
          {navigation.map(({ label, icon: Icon }) => (
            <button
              className={`nav-item${activePage === label ? ' is-active' : ''}`}
              key={label}
              onClick={() => { setActivePage(label); setNotice('') }}
              type="button"
              aria-current={activePage === label ? 'page' : undefined}
            >
              <Icon size={18} aria-hidden="true" /><span>{label}</span>
              {label === 'Overview' && <span className="nav-dot" />}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="sidebar-label">Configuration</div>
          <button className="nav-item muted-nav" type="button" onClick={() => setActivePage('Settings')}>
            <Settings2 size={18} aria-hidden="true" /><span>Settings</span>
          </button>
          <div className="build-note">
            <span className="build-note-icon"><CircleHelp size={16} aria-hidden="true" /></span>
            <p>Documents & analysis<br /><span>Rule-based review</span></p>
          </div>
        </div>
      </aside>

      <main className="main-panel">
        <header className="topbar">
          <div className="breadcrumb"><span>Workspace</span><span className="breadcrumb-slash">/</span><strong>{currentLabel}</strong></div>
          <div className={`connection-pill connection-${health.state}`}>
            {healthIcon}
            <span>{health.state === 'ready' ? health.backend === 'sqlite' ? 'SQLite local dev connected' : 'PostgreSQL connected' : health.state === 'degraded' ? 'Database unavailable' : health.state === 'loading' ? 'Checking services' : 'Service unavailable'}</span>
            {health.state !== 'loading' && <button className="health-retry" type="button" onClick={() => { setHealth({ state: 'loading', database: 'unknown' }); setRetryHealth((value) => value + 1) }} aria-label="Retry service check" title="Retry service check"><RefreshCw size={13} /></button>}
          </div>
        </header>

        {notice && <div className="global-notice" role="status"><CheckCircle2 size={16} />{notice}<button type="button" aria-label="Dismiss message" onClick={() => setNotice('')}><X size={15} /></button></div>}

        {activePage === 'Overview' && !projectId && (
          <Overview
            projects={projects}
            projectsLoading={projectsLoading}
            projectsError={projectsError}
            onOpenProject={openProject}
            onGoProjects={() => setActivePage('Projects')}
            onRetry={loadProjects}
          />
        )}

        {activePage === 'Projects' && !projectId && (
          <ProjectsPage
            projects={projects}
            loading={projectsLoading}
            error={projectsError}
            form={projectForm}
            busy={busy}
            onCreate={() => setProjectForm({ name: '', description: '' })}
            onEdit={(record) => setProjectForm(record)}
            onCancel={() => setProjectForm(null)}
            onSave={saveProject}
            onDelete={deleteProject}
            onOpen={openProject}
            onRetry={loadProjects}
          />
        )}

        {projectId && activePage === 'Projects' && (
          <ProjectWorkspace
            project={project}
            requirements={requirements}
            loading={workspaceLoading}
            error={workspaceError}
            form={requirementForm}
            busy={busy}
            onBack={closeProject}
            onAdd={() => setRequirementForm({ text: '', requirement_key: '', source_document: '', source_page: '', source_section: '' })}
            onEdit={(requirement) => setRequirementForm(requirement)}
            onCancel={() => setRequirementForm(null)}
            onSave={saveRequirement}
            onDelete={deleteRequirement}
            onClear={clearRequirements}
            onRetry={() => { setWorkspaceLoading(true); setWorkspaceError(''); setWorkspaceRetry((value) => value + 1) }}
          />
        )}

        {activePage === 'Documents' && (
          <DocumentsPage
            projectId={projectId}
            projects={projects}
            requirements={requirements}
            onChooseProject={(id) => openProject(id, 'Documents')}
            onReloadRequirements={async () => setRequirements(await api.requirements.list(projectId))}
          />
        )}

        {activePage === 'Analysis' && (
          <AnalysisPage projectId={projectId} projects={projects} onChooseProject={(id) => openProject(id, 'Analysis')} />
        )}

        {activePage === 'Improve Requirements' && <ImprovementPage projectId={projectId} projects={projects} requirements={requirements} onChooseProject={(id) => openProject(id, 'Improve Requirements')} />}
        {activePage === 'Test Cases' && <TestCasesPage projectId={projectId} projects={projects} onChooseProject={(id) => openProject(id, 'Test Cases')} />}
        {activePage === 'Traceability' && <TraceabilityPage projectId={projectId} projects={projects} onChooseProject={(id) => openProject(id, 'Traceability')} />}
        {activePage === 'Final Reports' && <FinalReportsPage projectId={projectId} projects={projects} onChooseProject={(id) => openProject(id, 'Final Reports')} />}

        {activePage === 'Settings' && <PlaceholderPage page="Settings" />}

        {activePage === 'Overview' && projectId && (
          <ProjectWorkspace
            project={project}
            requirements={requirements}
            loading={workspaceLoading}
            error={workspaceError}
            form={requirementForm}
            busy={busy}
            onBack={() => setActivePage('Projects')}
            onAdd={() => setRequirementForm({ text: '', requirement_key: '', source_document: '', source_page: '', source_section: '' })}
            onEdit={(requirement) => setRequirementForm(requirement)}
            onCancel={() => setRequirementForm(null)}
            onSave={saveRequirement}
            onDelete={deleteRequirement}
            onClear={clearRequirements}
            onRetry={() => { setWorkspaceLoading(true); setWorkspaceError(''); setWorkspaceRetry((value) => value + 1) }}
          />
        )}
      </main>
    </div>
  )
}

function Overview({ projects, projectsLoading, projectsError, onOpenProject, onGoProjects, onRetry }) {
  const [requirementCount, setRequirementCount] = useState(null)
  const [countError, setCountError] = useState('')

  useEffect(() => {
    let active = true
    async function countRequirements() {
      if (projectsLoading || projectsError) return
      setCountError('')
      try {
        const counts = await Promise.all(projects.map(async (project) => (
          (await api.requirements.list(project.id)).length
        )))
        if (active) setRequirementCount(counts.reduce((sum, count) => sum + count, 0))
      } catch (error) {
        if (active) setCountError(error.message)
      }
    }
    countRequirements()
    return () => { active = false }
  }, [projects, projectsError, projectsLoading])

  return (
    <div className="page-content">
      <section className="page-heading">
        <div>
          <p className="eyebrow"><span className="eyebrow-line" /> Requirement engineering workspace</p>
          <h1>Make every requirement <em>clear.</em></h1>
          <p className="page-intro">Organize original requirement statements and their source details before analysis.</p>
        </div>
        <button className="primary-button heading-action" type="button" onClick={onGoProjects}><Plus size={16} />New project</button>
      </section>
      <section className="status-grid" aria-label="Saved workspace data">
        <article className="status-card api-card"><div className="status-card-top"><span className="status-icon api-icon"><FolderKanban size={18} /></span><span className="card-kicker">01 / PROJECTS</span></div><h2>Saved projects</h2><div className="status-value">{projectsLoading ? 'Loading…' : projectsError ? 'Unavailable' : projects.length}</div><p className="card-caption">Records loaded from the API</p></article>
        <article className="status-card database-card"><div className="status-card-top"><span className="status-icon database-icon"><FileText size={18} /></span><span className="card-kicker">02 / REQUIREMENTS</span></div><h2>Saved requirements</h2><div className="status-value">{projectsLoading || requirementCount === null ? 'Loading…' : countError ? 'Unavailable' : requirementCount}</div><p className="card-caption">Counted from saved project records</p></article>
        <article className="status-card analysis-card"><div className="status-card-top"><span className="status-icon analysis-icon"><SearchCheck size={18} /></span><span className="card-kicker">03 / ANALYSIS</span></div><h2>Rule-based review</h2><div className="status-value"><span className="status-indicator dot-ready" />Available</div><p className="card-caption">Candidate findings require human review</p></article>
      </section>
      <section className="workspace-section">
        <div className="section-heading"><div><p className="eyebrow"><span className="eyebrow-line" /> Your workspace</p><h2>Recent projects</h2></div><button className="text-button" type="button" onClick={onGoProjects}>View all projects <span aria-hidden="true">→</span></button></div>
        {projectsError ? <ErrorState message={projectsError} onRetry={onRetry} /> : projectsLoading ? <LoadingState label="Loading saved projects" /> : projects.length === 0 ? <EmptyState title="No projects yet" message="Create a project to start saving requirements and source information." action="Create a project" onAction={onGoProjects} /> : (
          <div className="recent-project-list">{projects.slice(0, 4).map((project) => <button className="recent-project" key={project.id} type="button" onClick={() => onOpenProject(project.id)}><span className="recent-project-icon"><FolderKanban size={17} /></span><span className="recent-project-text"><strong>{project.name}</strong><small>{project.description || 'No description'}</small></span><span className="recent-project-date">{new Date(project.updated_at).toLocaleDateString()}</span><span className="project-chevron" aria-hidden="true">→</span></button>)}</div>
        )}
      </section>
      <footer className="page-footer"><span>ClearSpec <span className="footer-separator">/</span> Software requirement quality</span><span>Project management <span className="footer-separator">·</span> Phase 02</span></footer>
    </div>
  )
}

function ProjectsPage({ projects, loading, error, form, busy, onCreate, onEdit, onCancel, onSave, onDelete, onOpen, onRetry }) {
  return (
    <div className="page-content">
      <section className="section-heading page-section-heading"><div><p className="eyebrow"><span className="eyebrow-line" /> Workspace / Projects</p><h1 className="section-title">Projects</h1></div><button className="primary-button" type="button" onClick={onCreate}><Plus size={16} />New project</button></section>
      {form && <ProjectForm project={form} busy={busy} onSave={onSave} onCancel={onCancel} />}
      {error && <ErrorState message={error} onRetry={onRetry} />}
      {loading ? <LoadingState label="Loading projects" /> : projects.length === 0 ? <EmptyState title="No projects yet" message="Projects are stored in the database and will be available when you return." action="Create project" onAction={onCreate} /> : (
        <div className="project-table-wrap"><table className="data-table"><thead><tr><th>Project</th><th>Updated</th><th className="actions-heading">Actions</th></tr></thead><tbody>{projects.map((project) => <tr key={project.id}><td><button className="record-link" type="button" onClick={() => onOpen(project.id)}><span className="record-icon"><FolderKanban size={17} /></span><span><strong>{project.name}</strong><small>{project.description || 'No description'}</small></span></button></td><td>{new Date(project.updated_at).toLocaleString()}</td><td><div className="row-actions"><button className="icon-button" type="button" title="Edit project" aria-label={`Edit ${project.name}`} onClick={() => onEdit(project)}><Pencil size={15} /></button><button className="icon-button danger-action" type="button" title="Delete project" aria-label={`Delete ${project.name}`} onClick={() => onDelete(project)} disabled={busy}><Trash2 size={15} /></button></div></td></tr>)}</tbody></table></div>
      )}
    </div>
  )
}

function ProjectForm({ project, busy, onSave, onCancel }) {
  return (
    <form className="editor-panel project-editor" onSubmit={onSave}>
      <div className="editor-heading"><div><p className="eyebrow"><span className="eyebrow-line" /> Project details</p><h2>{project.id ? 'Edit project' : 'Create a project'}</h2></div><button className="icon-button" type="button" aria-label="Close form" onClick={onCancel}><X size={16} /></button></div>
      <label className="field-label">Project name<input autoFocus name="name" required maxLength="160" defaultValue={project.name} placeholder="e.g. Checkout service" /></label>
      <label className="field-label">Description <span className="optional-label">Optional</span><textarea name="description" rows="3" maxLength="10000" defaultValue={project.description} placeholder="What does this project cover?" /></label>
      <div className="form-actions"><button className="secondary-button" type="button" onClick={onCancel}>Cancel</button><button className="primary-button" type="submit" disabled={busy}>{busy ? <LoaderCircle className="spin" size={15} /> : <CheckCircle2 size={15} />}{project.id ? 'Save changes' : 'Create project'}</button></div>
    </form>
  )
}

function ProjectWorkspace({ project, requirements, loading, error, form, busy, onBack, onAdd, onEdit, onCancel, onSave, onDelete, onClear, onRetry }) {
  return (
    <div className="page-content">
      {(loading || !project) && !error ? <LoadingState label="Opening saved project" /> : error && !project ? <ErrorState message={error} onRetry={onRetry} /> : project && <>
        <button className="back-link" type="button" onClick={onBack}><ArrowLeft size={15} />All projects</button>
        <section className="section-heading page-section-heading project-heading"><div><p className="eyebrow"><span className="eyebrow-line" /> Project workspace</p><h1 className="section-title">{project.name}</h1><p className="page-intro">{project.description || 'No project description.'}</p></div><button className="primary-button" type="button" onClick={onAdd}><Plus size={16} />Add requirement</button></section>
        {error && <ErrorState message={error} onRetry={onRetry} />}
        {form && <RequirementForm requirement={form} busy={busy} onSave={onSave} onCancel={onCancel} />}
        <div className="section-heading requirements-heading"><div><p className="eyebrow"><span className="eyebrow-line" /> Saved source statements</p><h2>Requirements <span className="count-badge">{requirements.length}</span></h2></div>{requirements.length > 0 && <button className="clear-requirements-button" type="button" disabled={busy} onClick={onClear}><Trash2 size={14} />Clear all</button>}</div>
        {loading ? <LoadingState label="Loading saved requirements" /> : requirements.length === 0 ? <EmptyState title="No requirements saved" message="Add a requirement statement to this project. The exact text you enter will be retained as its original source." action="Add requirement" onAction={onAdd} /> : (
          <div className="requirement-list">{requirements.map((requirement) => <article className="requirement-row" key={requirement.id}>
            <div className="requirement-number">{requirement.requirement_key || requirement.id.slice(0, 8).toUpperCase()}</div>
            <div className="requirement-content"><p>{requirement.current_text}</p><div className="source-meta"><span>Source: {requirement.source_document || 'Manual entry'}</span>{requirement.source_page && <span>Page {requirement.source_page}</span>}{requirement.source_section && <span>{requirement.source_section}</span>}</div>{requirement.current_text !== requirement.original_text && <details className="original-toggle"><summary>View original source text</summary><p>{requirement.original_text}</p></details>}</div>
            <div className="row-actions requirement-actions"><button className="icon-button" type="button" title="Edit requirement" aria-label={`Edit requirement ${requirement.requirement_key || requirement.id.slice(0, 8)}`} onClick={() => onEdit(requirement)}><Pencil size={15} /></button><button className="icon-button danger-action" type="button" title="Delete requirement" aria-label="Delete requirement" onClick={() => onDelete(requirement)} disabled={busy}><Trash2 size={15} /></button></div>
          </article>)}</div>
        )}
      </>}
    </div>
  )
}

function RequirementForm({ requirement, busy, onSave, onCancel }) {
  return (
    <form className="editor-panel requirement-editor" onSubmit={onSave}>
      <div className="editor-heading"><div><p className="eyebrow"><span className="eyebrow-line" /> Requirement source</p><h2>{requirement.id ? 'Edit requirement' : 'Add a requirement'}</h2></div><button className="icon-button" type="button" aria-label="Close form" onClick={onCancel}><X size={16} /></button></div>
      <label className="field-label">Requirement text<textarea autoFocus required name="text" rows="5" maxLength="20000" defaultValue={requirement.current_text || requirement.text} placeholder="Enter one requirement statement" /></label>
      <div className="form-grid"><label className="field-label">Requirement key <span className="optional-label">Optional</span><input name="requirement_key" maxLength="80" defaultValue={requirement.requirement_key || ''} placeholder="e.g. PAY-01" /></label><label className="field-label">Source document <span className="optional-label">Optional</span><input name="source_document" maxLength="255" defaultValue={requirement.source_document || ''} placeholder="Document name" /></label><label className="field-label">Page <span className="optional-label">Optional</span><input type="number" min="1" name="source_page" defaultValue={requirement.source_page || ''} placeholder="Page number" /></label><label className="field-label">Section <span className="optional-label">Optional</span><input name="source_section" maxLength="255" defaultValue={requirement.source_section || ''} placeholder="Heading or section" /></label></div>
      {requirement.id && <p className="immutable-note">Editing changes the current wording only. The original saved text remains unchanged.</p>}
      <div className="form-actions"><button className="secondary-button" type="button" onClick={onCancel}>Cancel</button><button className="primary-button" type="submit" disabled={busy}>{busy ? <LoaderCircle className="spin" size={15} /> : <CheckCircle2 size={15} />}{requirement.id ? 'Save changes' : 'Add requirement'}</button></div>
    </form>
  )
}

function LoadingState({ label }) {
  return <div className="state-panel" role="status"><LoaderCircle className="spin" size={18} /><span>{label}…</span></div>
}

function ErrorState({ message, onRetry }) {
  return <div className="state-panel error-panel" role="alert"><AlertCircle size={18} /><span>{message}</span>{onRetry && <button className="text-button" type="button" onClick={onRetry}>Retry</button>}</div>
}

function EmptyState({ title, message, action, onAction }) {
  return <div className="empty-panel"><div className="empty-illustration" aria-hidden="true"><span className="paper paper-back" /><span className="paper paper-front"><i /><i /><i /></span></div><div className="empty-copy"><h3>{title}</h3><p>{message}</p>{action && <button className="secondary-button" type="button" onClick={onAction}><Plus size={15} />{action}</button>}</div></div>
}

function DocumentsPage({ projectId, projects, requirements, onChooseProject, onReloadRequirements }) {
  const [mode, setMode] = useState('file')
  const [filename, setFilename] = useState('manual-entry.txt')
  const [manualText, setManualText] = useState('')
  const [preview, setPreview] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function preparePreview(action) {
    setLoading(true)
    setError('')
    setNotice('')
    try {
      setPreview(await action())
    } catch (requestError) {
      setPreview(null)
      setError(requestError.message)
    } finally {
      setLoading(false)
    }
  }

  async function confirmImport() {
    if (!projectId || !preview) return
    setLoading(true)
    setError('')
    try {
      const result = await api.documents.confirmImport(
        projectId,
        preview.source_document,
        preview.items.map(({ text, requirement_key, source_page, source_section }) => ({
          text,
          requirement_key,
          source_page,
          source_section,
        })),
      )
      setNotice(`Imported ${result.imported_count} requirement segments. ${result.duplicate_count} duplicate warning(s) retained for review.`)
      setPreview(null)
      setManualText('')
      await onReloadRequirements()
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setLoading(false)
    }
  }

  if (!projectId) return <ProjectChooser page="Documents" projects={projects} onChooseProject={onChooseProject} />

  return (
    <div className="page-content">
      <section className="section-heading page-section-heading">
        <div><p className="eyebrow"><span className="eyebrow-line" /> Project / Documents</p><h1 className="section-title">Import requirements</h1><p className="page-intro">Preview and correct extracted statements before saving them to this project.</p></div>
        <span className="section-index">{requirements.length} SAVED</span>
      </section>
      {notice && <div className="import-notice" role="status"><CheckCircle2 size={16} />{notice}</div>}
      {error && <ErrorState message={error} />}
      <section className="import-panel">
        <div className="mode-tabs" role="tablist" aria-label="Import input type">
          <button type="button" role="tab" aria-selected={mode === 'file'} className={mode === 'file' ? 'is-selected' : ''} onClick={() => { setMode('file'); setError('') }}><FileUp size={15} />Document file</button>
          <button type="button" role="tab" aria-selected={mode === 'text'} className={mode === 'text' ? 'is-selected' : ''} onClick={() => { setMode('text'); setError('') }}><FileText size={15} />Paste text</button>
        </div>
        <div className="sample-file-row"><span>Want an example input?</span><a href="/demo-requirements.txt" download="demo-requirements.txt"><Download size={14} />Download demo TXT</a></div>
        {mode === 'file' ? (
          <label className="upload-zone"><input type="file" accept=".txt,.pdf,.docx,.png,.jpg,.jpeg,.bmp,.tif,.tiff,.webp,text/plain,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,image/png,image/jpeg,image/bmp,image/tiff,image/webp" disabled={loading} onChange={(event) => { const file = event.target.files?.[0]; if (file) { setFilename(file.name); preparePreview(() => api.documents.previewFile(projectId, file)) } }} /><span className="upload-icon"><FileUp size={21} /></span><strong>Choose a TXT, PDF, DOCX, or image file</strong><small>Maximum 10 MB. Files are parsed in memory and not retained as uploads.</small></label>
        ) : (
          <div className="manual-import-form"><label className="field-label">Document label<input value={filename} onChange={(event) => setFilename(event.target.value)} maxLength="255" placeholder="manual-entry.txt" /></label><label className="field-label">Requirement document text<textarea value={manualText} onChange={(event) => setManualText(event.target.value)} rows="8" maxLength={2_000_000} placeholder={'## Checkout\nREQ-01 The system shall ...\nREQ-02 The service shall ...'} /></label><div className="form-actions"><button className="primary-button" type="button" disabled={loading || !manualText.trim()} onClick={() => preparePreview(() => api.documents.previewText(projectId, filename, manualText))}>{loading ? <LoaderCircle className="spin" size={15} /> : <SearchCheck size={15} />}Preview statements</button></div></div>
        )}
      </section>
      {loading && !preview && <LoadingState label="Reading and segmenting document" />}
      {preview && <section className="preview-section">
        <div className="section-heading"><div><p className="eyebrow"><span className="eyebrow-line" /> Review before saving</p><h2>{preview.source_document}</h2><p className="preview-summary">{preview.items.length} extracted segments · {preview.duplicate_count} duplicate warning(s)</p></div><button className="secondary-button" type="button" onClick={() => setPreview(null)}>Discard preview</button></div>
        {preview.duplicate_count > 0 && <div className="duplicate-warning" role="status"><AlertCircle size={16} /><span>Potential duplicates are highlighted below. They are never removed automatically; all segments will be retained if confirmed.</span></div>}
        <div className="preview-list">{preview.items.map((item, index) => <article className={`preview-item${item.duplicate_matches.length ? ' has-duplicate' : ''}`} key={item.draft_id}>
          <div className="preview-item-head"><span>SEGMENT {String(index + 1).padStart(2, '0')}</span>{item.requirement_key && <span>{item.requirement_key}</span>}</div>
          <label className="field-label">Extracted text<textarea rows="3" value={item.text} onChange={(event) => setPreview((current) => ({ ...current, items: current.items.map((segment) => segment.draft_id === item.draft_id ? { ...segment, text: event.target.value } : segment) }))} /></label>
          <div className="preview-source">{item.source_page && <span>Page {item.source_page}</span>}{item.source_section && <span>{item.source_section}</span>}{item.duplicate_matches.map((match) => <strong key={match}>{match}</strong>)}</div>
        </article>)}</div>
        <div className="preview-confirm"><span>Confirming stores the statements as requirements. The original wording and source filename are retained.</span><button className="primary-button" type="button" disabled={loading || !preview.items.length} onClick={confirmImport}>{loading ? <LoaderCircle className="spin" size={15} /> : <CheckCircle2 size={15} />}Confirm import ({preview.items.length})</button></div>
      </section>}
    </div>
  )
}

function ProjectChooser({ page, projects, onChooseProject }) {
  return <div className="page-content"><p className="eyebrow"><span className="eyebrow-line" /> Workspace / {page}</p><h1 className="section-title">Choose a project</h1><p className="page-intro">Select a saved project to {page === 'Documents' ? 'preview and import requirements' : 'run or review analysis'}.</p>{projects.length ? <div className="recent-project-list">{projects.map((project) => <button className="recent-project" key={project.id} type="button" onClick={() => onChooseProject(project.id)}><span className="recent-project-icon"><FolderKanban size={17} /></span><span className="recent-project-text"><strong>{project.name}</strong><small>{project.description || 'No description'}</small></span><span className="project-chevron">→</span></button>)}</div> : <EmptyState title="No projects available" message="Create a project first, then return here to import requirements or analyze them." />}</div>
}

function AnalysisPage({ projectId, projects, onChooseProject }) {
  const [runs, setRuns] = useState([])
  const [selectedRunId, setSelectedRunId] = useState('')
  const [findings, setFindings] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [analysisMode, setAnalysisMode] = useState('rule_based')

  async function loadRuns() {
    if (!projectId) return
    setLoading(true)
    setError('')
    try {
      const savedRuns = await api.analysis.runs(projectId)
      setRuns(savedRuns)
      const nextId = selectedRunId && savedRuns.some((run) => run.id === selectedRunId) ? selectedRunId : savedRuns[0]?.id || ''
      setSelectedRunId(nextId)
      if (nextId) setFindings(await api.analysis.findings(projectId, nextId))
      else setFindings([])
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    let active = true
    async function fetchRuns() {
      if (!projectId) return
      try {
        const savedRuns = await api.analysis.runs(projectId)
        if (!active) return
        setRuns(savedRuns)
        const latestRun = savedRuns[0]
        if (latestRun) {
          setSelectedRunId(latestRun.id)
          setFindings(await api.analysis.findings(projectId, latestRun.id))
        }
      } catch (requestError) {
        if (active) setError(requestError.message)
      }
    }
    fetchRuns()
    return () => { active = false }
  }, [projectId])

  async function runAnalysis() {
    setLoading(true)
    setError('')
    setNotice('')
    try {
      const run = await api.analysis.runRules(projectId)
      setSelectedRunId(run.id)
      setRuns(await api.analysis.runs(projectId))
      setFindings(await api.analysis.findings(projectId, run.id))
      setAnalysisMode('rule_based')
      setNotice(`Rule-based review completed. ${run.id ? 'Findings are candidate issues for human review.' : ''}`)
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setLoading(false)
    }
  }

  async function runAssistantAnalysis() {
    setLoading(true)
    setError('')
    setNotice('')
    try {
      const result = await api.analysis.runAssistant(projectId)
      setSelectedRunId(result.run.id)
      setRuns(await api.analysis.runs(projectId))
      setFindings(result.findings)
      setAnalysisMode(result.mode)
      setNotice(result.mode === 'llm_rag'
        ? 'LLM + RAG analysis completed. Findings remain candidates for human review.'
        : `AI services unavailable; completed a rule-based fallback instead. ${result.fallback_reason || ''}`)
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setLoading(false)
    }
  }

  async function selectRun(runId) {
    setSelectedRunId(runId)
    setFindings([])
    setLoading(true)
    setError('')
    try {
      setFindings(await api.analysis.findings(projectId, runId))
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setLoading(false)
    }
  }

  async function recordDecision(finding, decision) {
    try {
      await api.analysis.review(projectId, selectedRunId, finding.id, decision)
      setFindings((current) => current.map((item) => item.id === finding.id ? { ...item, review_status: decision } : item))
      setNotice(`Review decision saved: ${decision.replaceAll('_', ' ')}. Source requirement text was not changed.`)
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  if (!projectId) return <ProjectChooser page="Analysis" projects={projects} onChooseProject={onChooseProject} />
  const currentRun = runs.find((run) => run.id === selectedRunId)

  return (
    <div className="page-content">
      <section className="section-heading page-section-heading"><div><p className="eyebrow"><span className="eyebrow-line" /> Project / Analysis</p><h1 className="section-title">Requirement review</h1><p className="page-intro">Findings are candidates for human review, not confirmed defects.</p></div><div className="analysis-run-actions"><button className="secondary-button" type="button" disabled={loading} onClick={runAnalysis}>{loading ? <LoaderCircle className="spin" size={15} /> : <Play size={15} />}Run rules</button><button className="primary-button" type="button" disabled={loading} onClick={runAssistantAnalysis}>{loading ? <LoaderCircle className="spin" size={15} /> : <Sparkles size={15} />}Run LLM + RAG</button></div></section>
      {notice && <div className="import-notice" role="status"><CheckCircle2 size={16} />{notice}</div>}
      {error && <ErrorState message={error} onRetry={loadRuns} />}
      <section className="analysis-mode-note"><SearchCheck size={17} /><div><strong>{analysisMode === 'llm_rag' ? 'LLM + RAG mode' : analysisMode === 'rule_based_fallback' ? 'Rule-based fallback mode' : 'Rule-based mode'}</strong><span>Rule checks cover vague wording, missing criteria, terminology, and explicit same-action performance, quota, or permission conflicts. LLM + RAG requires configured credentials and embeddings; unavailable services fall back to rules and are labeled. All findings need human review.</span></div></section>
      {runs.length > 0 && <div className="analysis-history"><label className="field-label">Saved analysis run<select value={selectedRunId} onChange={(event) => selectRun(event.target.value)}>{runs.map((run) => <option value={run.id} key={run.id}>{new Date(run.created_at).toLocaleString()} · {run.analysis_method} · {run.status}</option>)}</select></label><span>{currentRun ? `${currentRun.analysis_method} / ${currentRun.status}` : ''}</span></div>}
      {loading && <LoadingState label="Loading or running analysis" />}
      {!loading && runs.length === 0 && !error && <EmptyState title="No analysis history" message="Save requirements in this project, then run rule checks. Findings are not generated until you start an analysis." />}
      {!loading && currentRun && findings.length === 0 && <EmptyState title="No candidate findings" message="The rule checks did not identify candidates for this run. This does not prove that the requirements are complete or defect-free." />}
      {!loading && findings.length > 0 && <>
        <div className="finding-toolbar"><span>{findings.length} candidate finding(s)</span><span>{findings.filter((finding) => finding.review_status === 'pending').length} awaiting review</span></div>
        <div className="finding-list">{findings.map((finding) => <article className="finding-card" key={finding.id}>
          <header><span className={`finding-category category-${finding.category}`}>{finding.category.replaceAll('_', ' ')}</span><span className={`severity severity-${finding.severity}`}>{finding.severity}</span><span className="review-chip">{finding.review_status.replaceAll('_', ' ')}</span></header>
          <div className="finding-target"><span>Affected: {finding.requirement?.requirement_key || finding.requirement_id.slice(0, 8).toUpperCase()}</span>{finding.requirement?.source_document && <span>{finding.requirement.source_document}{finding.requirement.source_page ? ` · page ${finding.requirement.source_page}` : ''}{finding.requirement.source_section ? ` · ${finding.requirement.source_section}` : ''}</span>}{finding.related_requirements.map((item) => <span key={item.id}>Related: {item.requirement_key || item.id.slice(0, 8)}</span>)}</div>
          {finding.requirement?.current_text && <p className="finding-source-text">{finding.requirement.current_text}</p>}
          <blockquote>{finding.evidence}</blockquote>
          <p className="finding-explanation">{finding.explanation}</p>
          <p className="finding-question"><strong>Clarification:</strong> {finding.clarification_question || 'Review whether the evidence indicates a project-specific issue.'}</p>
          {finding.impact && <p className="finding-question"><strong>Potential impact:</strong> {finding.impact}</p>}
          {finding.assumptions && <p className="assumption-note"><strong>Assumptions to confirm:</strong> {finding.assumptions}</p>}
          <footer><span>{finding.analysis_method} · {finding.analysis_method === 'llm' ? 'model-assessed confidence (uncalibrated)' : 'heuristic certainty'} {Math.round((finding.confidence || 0) * 100)}% · candidate only</span><div className="review-actions"><button className="secondary-button" type="button" onClick={() => recordDecision(finding, 'accepted')} disabled={finding.review_status === 'accepted'}>Accept</button><button className="secondary-button" type="button" onClick={() => recordDecision(finding, 'rejected')} disabled={finding.review_status === 'rejected'}>Reject</button><button className="text-button" type="button" onClick={() => recordDecision(finding, 'needs_clarification')}>Needs clarification</button></div></footer>
        </article>)}</div>
      </>}
    </div>
  )
}

function PlaceholderPage({ page }) {
  return <div className="page-content not-ready-page"><p className="eyebrow"><span className="eyebrow-line" /> Workspace / {page}</p><h1>{page}</h1><div className="not-ready-panel"><span className="status-icon pending-icon"><CircleHelp size={19} aria-hidden="true" /></span><div><h2>Not implemented in this phase</h2><p>Document import and analysis are planned for later phases. No sample findings or generated analysis are displayed.</p></div></div></div>
}

export default App