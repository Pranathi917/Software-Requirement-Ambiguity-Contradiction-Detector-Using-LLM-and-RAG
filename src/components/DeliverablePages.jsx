import { useEffect, useState } from 'react'
import { AlertCircle, CheckCircle2, Download, FileText, LoaderCircle, Pencil, Plus, Sparkles } from 'lucide-react'
import { api } from '../services/api'

export function ProjectChooser({ page, projects, onChooseProject }) {
  return <div className="page-content"><p className="eyebrow"><span className="eyebrow-line" /> Workspace / {page}</p><h1 className="section-title">Choose a project</h1><p className="page-intro">Select a saved project to work with its requirements and engineering deliverables.</p>{projects.length ? <div className="recent-project-list">{projects.map((project) => <button className="recent-project" key={project.id} type="button" onClick={() => onChooseProject(project.id)}><span className="recent-project-icon"><FileText size={17} /></span><span className="recent-project-text"><strong>{project.name}</strong><small>{project.description || 'No description'}</small></span><span className="project-chevron">→</span></button>)}</div> : <EmptyState title="No projects available" message="Create a project first, then return here." />}</div>
}

export function EmptyState({ title, message }) {
  return <div className="state-panel"><FileText size={18} /><div><strong>{title}</strong><p>{message}</p></div></div>
}

export function ErrorState({ error, onRetry }) {
  return <div className="state-panel error-panel" role="alert"><AlertCircle size={18} /><span>{error}</span>{onRetry && <button className="text-button" type="button" onClick={onRetry}>Retry</button>}</div>
}

export function ImprovementPage({ projectId, projects, requirements, onChooseProject }) {
  const [selectedId, setSelectedId] = useState('')
  const selected = requirements.find((item) => item.id === selectedId) || requirements[0]
  const [revisions, setRevisions] = useState([])
  const [criteria, setCriteria] = useState([])
  const [findings, setFindings] = useState([])
  const [related, setRelated] = useState([])
  const [revisionText, setRevisionText] = useState('')
  const [criterionText, setCriterionText] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const revision = revisions[0]

  async function load(requirementId = selected?.id) {
    if (!projectId || !requirementId) return
    setLoading(true)
    setError('')
    try {
      const [revisionRows, allCriteria, runs] = await Promise.all([
        api.deliverables.revisions(projectId, requirementId),
        api.deliverables.acceptanceCriteria(projectId),
        api.analysis.runs(projectId),
      ])
      const findingsForLatestRun = runs[0] ? await api.analysis.findings(projectId, runs[0].id) : []
      setRevisions(revisionRows)
      setRevisionText(revisionRows[0]?.revised_text || '')
      setCriteria(allCriteria.filter((item) => item.requirement_id === requirementId))
      setFindings(findingsForLatestRun.filter((item) => item.requirement_id === requirementId))
      setRelated([])
    } catch (requestError) { setError(requestError.message) }
    finally { setLoading(false) }
  }

  useEffect(() => {
    let active = true
    async function fetchRequirementData() {
      if (!projectId || !selected?.id) return
      try {
        const [revisionRows, allCriteria, runs] = await Promise.all([
          api.deliverables.revisions(projectId, selected.id),
          api.deliverables.acceptanceCriteria(projectId),
          api.analysis.runs(projectId),
        ])
        const latestFindings = runs[0] ? await api.analysis.findings(projectId, runs[0].id) : []
        if (!active) return
        setRevisions(revisionRows)
        setRevisionText(revisionRows[0]?.revised_text || '')
        setCriteria(allCriteria.filter((item) => item.requirement_id === selected.id))
        setFindings(latestFindings.filter((item) => item.requirement_id === selected.id))
        setRelated([])
      } catch (requestError) {
        if (active) setError(requestError.message)
      }
    }
    fetchRequirementData()
    return () => { active = false }
  }, [projectId, selected?.id])

  async function generate() {
    if (!selected) return
    setLoading(true)
    setError('')
    try {
      const result = await api.deliverables.improve(projectId, selected.id)
      setNotice('LLM revision draft generated. Original wording was not changed.')
      await load(selected.id)
      setRevisionText(result.revised_text)
    } catch (requestError) { setError(requestError.message) }
    finally { setLoading(false) }
  }

  async function fetchRelated() {
    if (!selected) return
    setLoading(true)
    setError('')
    try { setRelated(await api.deliverables.related(projectId, selected.id)) }
    catch (requestError) { setError(requestError.message) }
    finally { setLoading(false) }
  }

  async function saveRevision() {
    if (!revision) return
    setLoading(true)
    try {
      await api.deliverables.updateRevision(projectId, revision.id, { revised_text: revisionText })
      setNotice('Revision draft saved. Original wording remains unchanged.')
      await load(selected.id)
    } catch (requestError) { setError(requestError.message) }
    finally { setLoading(false) }
  }

  async function decide(decision) {
    if (!revision) return
    setLoading(true)
    try {
      await api.deliverables.decideRevision(projectId, revision.id, decision)
      setNotice(`Revision ${decision}. The original requirement was preserved.`)
      await load(selected.id)
    } catch (requestError) { setError(requestError.message) }
    finally { setLoading(false) }
  }

  async function addCriterion(event) {
    event.preventDefault()
    if (!selected || !criterionText.trim()) return
    setLoading(true)
    try {
      await api.deliverables.createCriterion(projectId, selected.id, {
        criterion_text: criterionText,
        revised_requirement_id: revision?.id || null,
      })
      setCriterionText('')
      setNotice('Acceptance criterion saved as pending review.')
      await load(selected.id)
    } catch (requestError) { setError(requestError.message) }
    finally { setLoading(false) }
  }

  async function updateCriterion(criterion, status) {
    try {
      await api.deliverables.updateCriterion(projectId, criterion.id, { status })
      setCriteria((current) => current.map((item) => item.id === criterion.id ? { ...item, status } : item))
    } catch (requestError) { setError(requestError.message) }
  }

  if (!projectId) return <ProjectChooser page="Requirement Improvement" projects={projects} onChooseProject={onChooseProject} />
  if (!requirements.length) return <div className="page-content"><EmptyState title="No requirements to improve" message="Add or import requirements into this project first." /></div>
  return <div className="page-content">
    <section className="section-heading page-section-heading"><div><p className="eyebrow"><span className="eyebrow-line" /> Project / Improvement</p><h1 className="section-title">Requirement improvement</h1><p className="page-intro">Original wording stays unchanged; revisions are separate drafts until approved.</p></div></section>
    {error && <ErrorState error={error} onRetry={() => load()} />}
    {notice && <div className="import-notice" role="status"><CheckCircle2 size={16} />{notice}</div>}
    <label className="field-label">Select requirement<select value={selected?.id || ''} onChange={(event) => setSelectedId(event.target.value)}>{requirements.map((item) => <option value={item.id} key={item.id}>{item.requirement_key || item.id.slice(0, 8)} · {item.current_text.slice(0, 90)}</option>)}</select></label>
    {selected && <div className="improvement-columns">
      <section className="improvement-column"><p className="eyebrow"><span className="eyebrow-line" /> Original source (immutable)</p><article className="source-requirement"><strong>{selected.requirement_key || selected.id}</strong><p>{selected.original_text}</p><small>{selected.source_document || 'Manual entry'}{selected.source_page ? ` · page ${selected.source_page}` : ''}{selected.source_section ? ` · ${selected.source_section}` : ''}</small></article>
        <div className="section-heading compact-heading"><h2>Detected issues</h2><button className="text-button" type="button" disabled={loading} onClick={fetchRelated}>Retrieve related</button></div>
        {findings.length ? findings.map((item) => <article className="mini-finding" key={item.id}><strong>{item.category.replaceAll('_', ' ')} · {item.severity}</strong><blockquote>{item.evidence}</blockquote><p>{item.explanation}</p></article>) : <p className="muted-copy">No saved findings for this requirement in the latest analysis run.</p>}
        {related.length > 0 && <div className="related-list"><h3>Related project requirements</h3>{related.map((item) => <article key={item.requirement_id}><strong>{item.requirement_key || item.requirement_id.slice(0, 8)}</strong><p>{item.text}</p><small>Cosine similarity: {item.cosine_similarity}</small></article>)}</div>}
      </section>
      <section className="improvement-column"><div className="section-heading compact-heading"><div><p className="eyebrow"><span className="eyebrow-line" /> Proposed revision</p><span className="review-chip">{revision?.review_status || 'not generated'}</span></div><button className="primary-button" type="button" disabled={loading} onClick={generate}>{loading ? <LoaderCircle className="spin" size={15} /> : <Sparkles size={15} />}Generate with LLM</button></div>
        {revision ? <><label className="field-label">Edit proposed wording<textarea rows="5" value={revisionText} onChange={(event) => setRevisionText(event.target.value)} disabled={revision.review_status === 'accepted'} /></label><p className="muted-copy">{revision.rationale}</p>{revision.assumptions && <p className="assumption-note">Requires confirmation: {revision.assumptions}</p>}{revision.review_status !== 'accepted' && <div className="review-actions"><button className="secondary-button" type="button" disabled={loading} onClick={saveRevision}>Save edits</button><button className="primary-button" type="button" disabled={loading} onClick={() => decide('accepted')}>Accept</button><button className="secondary-button" type="button" disabled={loading} onClick={() => decide('rejected')}>Reject</button></div>}</> : <EmptyState title="No revision draft" message="Connect a local Ollama model or configure hosted LLM credentials. Rewrites are never fabricated when a model is unavailable." />}
        <div className="section-heading compact-heading criteria-heading"><h2>Acceptance criteria</h2></div>{criteria.map((criterion) => <article className="criterion-row" key={criterion.id}><p>{criterion.criterion_text}</p><select aria-label="Acceptance criterion review status" value={criterion.status} onChange={(event) => updateCriterion(criterion, event.target.value)}><option value="pending">Pending</option><option value="accepted">Accepted</option><option value="rejected">Rejected</option></select></article>)}
        <form className="criterion-add" onSubmit={addCriterion}><label className="field-label">Add criterion<input value={criterionText} onChange={(event) => setCriterionText(event.target.value)} placeholder="Only add criteria supported by project information" /></label><button className="secondary-button" type="submit" disabled={loading || !criterionText.trim()}><Plus size={14} />Add</button></form>
      </section>
    </div>}
  </div>
}

export function TestCasesPage({ projectId, projects, onChooseProject }) {
  const [cases, setCases] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [editing, setEditing] = useState(null)
  async function loadCases() {
    if (!projectId) return
    setLoading(true)
    try { setCases(await api.deliverables.testCases(projectId)); setError('') }
    catch (requestError) { setError(requestError.message) }
    finally { setLoading(false) }
  }
  useEffect(() => {
    let active = true
    async function fetchCases() {
      if (!projectId) return
      try {
        const savedCases = await api.deliverables.testCases(projectId)
        if (active) { setCases(savedCases); setError('') }
      } catch (requestError) {
        if (active) setError(requestError.message)
      } finally {
        if (active) setLoading(false)
      }
    }
    fetchCases()
    return () => { active = false }
  }, [projectId])
  async function generateCases() {
    setLoading(true)
    try { const result = await api.deliverables.generateTestCases(projectId); setNotice(`${result.generated_count} test case(s) generated from accepted criteria.`); await loadCases() }
    catch (requestError) { setError(requestError.message) }
    finally { setLoading(false) }
  }
  async function saveCase(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const payload = Object.fromEntries(['scenario', 'preconditions', 'test_steps', 'expected_result', 'test_type', 'review_status'].map((key) => [key, form.get(key)]))
    setLoading(true)
    try { await api.deliverables.updateTestCase(projectId, editing.id, payload); setEditing(null); await loadCases(); setNotice('Test case edits saved.') }
    catch (requestError) { setError(requestError.message) }
    finally { setLoading(false) }
  }
  if (!projectId) return <ProjectChooser page="Test Cases" projects={projects} onChooseProject={onChooseProject} />
  return <div className="page-content"><section className="section-heading page-section-heading"><div><p className="eyebrow"><span className="eyebrow-line" /> Project / Verification</p><h1 className="section-title">Test cases</h1><p className="page-intro">Generated only from accepted acceptance criteria; review before execution.</p></div><button className="primary-button" type="button" onClick={generateCases} disabled={loading}>{loading ? <LoaderCircle className="spin" size={15} /> : <Plus size={15} />}Generate test cases</button></section>{notice && <div className="import-notice" role="status"><CheckCircle2 size={16} />{notice}</div>}{error && <ErrorState error={error} onRetry={loadCases} />}<div className="deliverable-actions"><a href={api.downloadUrl(`/projects/${projectId}/test-cases.csv`)}><Download size={14} />Export CSV</a></div>{loading && !cases.length ? <div className="state-panel">Loading test cases…</div> : cases.length ? <div className="test-case-list">{cases.map((item) => <article className="test-case-card" key={item.id}><header><strong>{item.test_case_key}</strong><span>{item.test_type}</span><span>{item.review_status}</span><button className="icon-button" type="button" aria-label={`Edit ${item.test_case_key}`} onClick={() => setEditing(item)}><Pencil size={14} /></button></header><p className="test-case-scenario">{item.scenario}</p><p><strong>Requirement:</strong> {item.requirement.requirement_key || item.requirement_id}</p><p><strong>Preconditions:</strong> {item.preconditions || 'None specified'}</p><p><strong>Steps:</strong><br />{item.test_steps}</p><p><strong>Expected:</strong> {item.expected_result}</p>{editing?.id === item.id && <form className="editor-panel" onSubmit={saveCase}><label className="field-label">Scenario<input name="scenario" defaultValue={item.scenario} required /></label><label className="field-label">Preconditions<textarea name="preconditions" defaultValue={item.preconditions} /></label><label className="field-label">Steps<textarea name="test_steps" defaultValue={item.test_steps} required /></label><label className="field-label">Expected result<textarea name="expected_result" defaultValue={item.expected_result} required /></label><div className="form-grid"><label className="field-label">Type<select name="test_type" defaultValue={item.test_type}>{['positive','negative','boundary','security','performance'].map((value) => <option key={value}>{value}</option>)}</select></label><label className="field-label">Review<select name="review_status" defaultValue={item.review_status}>{['pending','accepted','rejected'].map((value) => <option key={value}>{value}</option>)}</select></label></div><div className="form-actions"><button className="secondary-button" type="button" onClick={() => setEditing(null)}>Cancel</button><button className="primary-button" type="submit">Save test case</button></div></form>}</article>)}</div> : !error && <EmptyState title="No test cases yet" message="Accept an SRS revision and acceptance criterion, then generate test cases." />}</div>
}

export function TraceabilityPage({ projectId, projects, onChooseProject }) {
  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    async function fetchRows() {
      if (!projectId) return
      try {
        const value = await api.deliverables.traceability(projectId)
        if (active) { setRows(value); setError('') }
      } catch (requestError) {
        if (active) setError(requestError.message)
      } finally {
        if (active) setLoading(false)
      }
    }
    fetchRows()
    return () => { active = false }
  }, [projectId])
  if (!projectId) return <ProjectChooser page="Traceability" projects={projects} onChooseProject={onChooseProject} />
  return <div className="page-content"><section className="section-heading page-section-heading"><div><p className="eyebrow"><span className="eyebrow-line" /> Project / Coverage</p><h1 className="section-title">Traceability matrix</h1><p className="page-intro">Original requirement → issue → approved revision → acceptance criteria → test case.</p></div><a className="primary-button" href={api.downloadUrl(`/projects/${projectId}/traceability.csv`)}><Download size={15} />Export CSV</a></section>{error && <ErrorState error={error} />}{loading && <div className="state-panel">Loading traceability data…</div>}{!loading && rows.length === 0 && !error && <EmptyState title="No requirements to trace" message="Add requirements to populate the project traceability matrix." />}{rows.length > 0 && <div className="project-table-wrap"><table className="data-table traceability-table"><thead><tr><th>Requirement</th><th>Detected issue</th><th>Approved revision</th><th>Acceptance criteria</th><th>Test case IDs</th><th>Status</th></tr></thead><tbody>{rows.map((row) => <tr key={row.requirement_id}><td><strong>{row.requirement_id}</strong><small>{row.original_requirement}</small></td><td>{row.detected_issues || '—'}</td><td>{row.revised_requirement || '—'}</td><td>{row.acceptance_criteria || '—'}</td><td>{row.test_case_ids || '—'}</td><td>{row.review_status}</td></tr>)}</tbody></table></div>}</div>
}

export function FinalReportsPage({ projectId, projects, onChooseProject }) {
  const [report, setReport] = useState(null)
  const [artifacts, setArtifacts] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  async function load() {
    if (!projectId) return
    setLoading(true)
    try { const [metrics, savedArtifacts] = await Promise.all([api.deliverables.qualityReport(projectId), api.deliverables.artifacts(projectId)]); setReport(metrics); setArtifacts(savedArtifacts); setError('') }
    catch (requestError) { setError(requestError.message) }
    finally { setLoading(false) }
  }
  useEffect(() => {
    let active = true
    async function fetchReports() {
      if (!projectId) return
      try {
        const [metrics, savedArtifacts] = await Promise.all([api.deliverables.qualityReport(projectId), api.deliverables.artifacts(projectId)])
        if (active) { setReport(metrics); setArtifacts(savedArtifacts); setError('') }
      } catch (requestError) {
        if (active) setError(requestError.message)
      } finally {
        if (active) setLoading(false)
      }
    }
    fetchReports()
    return () => { active = false }
  }, [projectId])
  async function generate(format) {
    setLoading(true)
    setError('')
    try { const artifact = await api.deliverables.generateSrs(projectId, format); setNotice(`Generated ${artifact.file_name}. Unresolved requirements are listed separately.`); await load() }
    catch (requestError) { setError(requestError.message) }
    finally { setLoading(false) }
  }
  if (!projectId) return <ProjectChooser page="Final Reports" projects={projects} onChooseProject={onChooseProject} />
  return <div className="page-content"><section className="section-heading page-section-heading"><div><p className="eyebrow"><span className="eyebrow-line" /> Project / Deliverables</p><h1 className="section-title">Final reports</h1><p className="page-intro">SRS includes accepted revisions only; unresolved requirements are explicitly identified.</p></div></section>{notice && <div className="import-notice" role="status"><CheckCircle2 size={16} />{notice}</div>}{error && <ErrorState error={error} onRetry={load} />}{loading && !report && <div className="state-panel">Calculating project report…</div>}{report && <><section className="quality-report-head"><div><span className="quality-score">{report.quality_score}</span><span className="quality-score-label">/ 100 approved-revision coverage</span></div><p>{report.quality_score_formula} {report.quality_score_basis}</p></section><div className="report-metrics-grid">{[['Total requirements',report.total_requirements],['Analyzed',report.requirements_analyzed],['Ambiguous',report.ambiguous_requirements],['Contradiction pairs',report.contradictory_requirement_pairs],['Missing information',report.missing_information_findings],['Accepted findings',report.accepted_findings],['Rejected findings',report.rejected_findings],['Unresolved requirements',report.unresolved_requirements],['Approved revisions',report.approved_revised_requirements],['Test cases',report.generated_test_cases]].map(([label,value]) => <div className="report-metric" key={label}><span>{label}</span><strong>{value}</strong></div>)}</div><div className="report-export-actions"><button className="primary-button" type="button" disabled={loading} onClick={() => generate('docx')}>Generate Final SRS (DOCX)</button><button className="secondary-button" type="button" disabled={loading} onClick={() => generate('pdf')}>Generate Final SRS (PDF)</button><a className="secondary-button" href={api.downloadUrl(`/projects/${projectId}/quality-report.pdf`)}><Download size={14} />Quality report PDF</a><a className="secondary-button" href={api.downloadUrl(`/projects/${projectId}/traceability.csv`)}><Download size={14} />Traceability CSV</a></div><section className="workspace-section"><div className="section-heading"><h2>Generated SRS documents</h2></div>{artifacts.length ? <div className="recent-project-list">{artifacts.map((artifact) => <a className="recent-project artifact-link" key={artifact.id} href={api.downloadUrl(`/projects/${projectId}/srs/artifacts/${artifact.id}/download`)}><span className="recent-project-icon"><FileText size={16} /></span><span className="recent-project-text"><strong>{artifact.file_name}</strong><small>{artifact.format.toUpperCase()} · {new Date(artifact.created_at).toLocaleString()}</small></span><Download size={15} /></a>)}</div> : <EmptyState title="No SRS generated" message="Generate DOCX or PDF after reviewing and accepting requirement revisions." />}</section></>}</div>
}
