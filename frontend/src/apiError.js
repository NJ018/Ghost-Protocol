// An error response from the API: `status` is the HTTP status, `message` Django's "detail".
// In its own file so api.js and sampleApi.js can both use it without importing each other.
export class ApiError extends Error {
  constructor(status, message) {
    super(message)
    this.status = status
  }
}
