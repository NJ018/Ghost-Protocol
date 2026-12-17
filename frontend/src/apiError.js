// An error response from the API, with field-level problems when Django supplies them.
// In its own file so api.js and sampleApi.js can both use it without importing each other.
export class ApiError extends Error {
  constructor(status, message, problems = []) {
    super(message)
    this.status = status
    this.problems = problems
  }
}
