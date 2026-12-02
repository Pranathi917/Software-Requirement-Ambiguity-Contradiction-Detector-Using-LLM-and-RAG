const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api').replace(/\/$/, '')

export class ApiError extends Error {
  constructor(message, status, code) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

async function request(path, options = {}) {
  const { allowHttpErrors = false, ...fetchOptions } = options
  let response
  try {
    response = await fetch(`${apiBaseUrl}${path}`, {
      ...fetchOptions,
      headers: {
        ...(typeof fetchOptions.body === 'string' ? { 'Content-Type': 'application/json' } : {}),
        ...fetchOptions.headers,
      },
    })
  } catch {
    throw new ApiError('Cannot reach the API. Start the FastAPI server and try again.', 0, 'network_error')
  }

  if (response.status === 204) return null

  const payload = await response.json().catch(() => null)
  if (!response.ok && !allowHttpErrors) {
    const error = payload?.error
    const detail = error?.details?.map((item) => item.message).join('; ')
    throw new ApiError(detail || error?.message || 'The request could not be completed.', response.status, error?.code)
  }
  return payload
}

const jsonBody = (method, body) => ({ method, body: JSON.stringify(body) })
const projectPath = (projectId) => `/projects/${encodeURIComponent(projectId)}`

export const api = {
  downloadUrl: (path) => `${apiBaseUrl}${path}`,
  health: () => request('/health', { allowHttpErrors: true }),
  projects: {
    list: () => request('/projects'),
    get: (projectId) => request(projectPath(projectId)),
    create: (data) => request('/projects', jsonBody('POST', data)),
    update: (projectId, data) => request(projectPath(projectId), jsonBody('PATCH', data)),
    remove: (projectId) => request(projectPath(projectId), { method: 'DELETE' }),
  },
  requirements: {
    list: (projectId) => request(`${projectPath(projectId)}/requirements`),
    clear: (projectId) => request(`${projectPath(projectId)}/requirements`, { method: 'DELETE' }),
    create: (projectId, data) => request(`${projectPath(projectId)}/requirements`, jsonBody('POST', data)),
    update: (projectId, requirementId, data) => request(
      `${projectPath(projectId)}/requirements/${encodeURIComponent(requirementId)}`,
      jsonBody('PATCH', data),
    ),
    remove: (projectId, requirementId) => request(
      `${projectPath(projectId)}/requirements/${encodeURIComponent(requirementId)}`,
      { method: 'DELETE' },
    ),
  },
  documents: {
    previewFile: (projectId, file) => {
      const body = new FormData()
      body.append('file', file)
      return request(`${projectPath(projectId)}/documents/preview`, { method: 'POST', body })
    },
    previewText: (projectId, filename, text) => request(
      `${projectPath(projectId)}/documents/preview-text`,
      jsonBody('POST', { filename, text }),
    ),
    confirmImport: (projectId, sourceDocument, items) => request(
      `${projectPath(projectId)}/documents/import`,
      jsonBody('POST', { source_document: sourceDocument, items }),
    ),
  },
  analysis: {
    runs: (projectId) => request(`${projectPath(projectId)}/analysis-runs`),
    findings: (projectId, runId) => request(
      `${projectPath(projectId)}/analysis-runs/${encodeURIComponent(runId)}/findings`,
    ),
    runRules: (projectId) => request(
      `${projectPath(projectId)}/analysis-runs/run-rule-analysis`,
      { method: 'POST' },
    ),
    runAssistant: (projectId) => request(`${projectPath(projectId)}/assistant/run`, { method: 'POST' }),
    review: (projectId, runId, findingId, decision) => request(
      `${projectPath(projectId)}/analysis-runs/${encodeURIComponent(runId)}/findings/${encodeURIComponent(findingId)}/review-decisions`,
      jsonBody('POST', { decision }),
    ),
  },
  deliverables: {
    index: (projectId) => request(`${projectPath(projectId)}/assistant/index`, { method: 'POST' }),
    related: (projectId, requirementId) => request(`${projectPath(projectId)}/requirements/${encodeURIComponent(requirementId)}/related`),
    revisions: (projectId, requirementId) => request(`${projectPath(projectId)}/requirements/${encodeURIComponent(requirementId)}/revisions`),
    createRevision: (projectId, requirementId, data) => request(`${projectPath(projectId)}/requirements/${encodeURIComponent(requirementId)}/revisions`, jsonBody('POST', data)),
    improve: (projectId, requirementId) => request(`${projectPath(projectId)}/requirements/${encodeURIComponent(requirementId)}/improve`, { method: 'POST' }),
    updateRevision: (projectId, revisionId, data) => request(`${projectPath(projectId)}/revisions/${encodeURIComponent(revisionId)}`, jsonBody('PATCH', data)),
    decideRevision: (projectId, revisionId, decision) => request(`${projectPath(projectId)}/revisions/${encodeURIComponent(revisionId)}/decision`, jsonBody('POST', { decision })),
    acceptanceCriteria: (projectId) => request(`${projectPath(projectId)}/acceptance-criteria`),
    createCriterion: (projectId, requirementId, data) => request(`${projectPath(projectId)}/requirements/${encodeURIComponent(requirementId)}/acceptance-criteria`, jsonBody('POST', data)),
    updateCriterion: (projectId, criterionId, data) => request(`${projectPath(projectId)}/acceptance-criteria/${encodeURIComponent(criterionId)}`, jsonBody('PATCH', data)),
    testCases: (projectId) => request(`${projectPath(projectId)}/test-cases`),
    generateTestCases: (projectId) => request(`${projectPath(projectId)}/test-cases/generate`, { method: 'POST' }),
    updateTestCase: (projectId, caseId, data) => request(`${projectPath(projectId)}/test-cases/${encodeURIComponent(caseId)}`, jsonBody('PATCH', data)),
    traceability: (projectId) => request(`${projectPath(projectId)}/traceability`),
    qualityReport: (projectId) => request(`${projectPath(projectId)}/quality-report`),
    generateSrs: (projectId, format) => request(`${projectPath(projectId)}/srs/generate?format=${encodeURIComponent(format)}`, { method: 'POST' }),
    artifacts: (projectId) => request(`${projectPath(projectId)}/srs/artifacts`),
  },
}
