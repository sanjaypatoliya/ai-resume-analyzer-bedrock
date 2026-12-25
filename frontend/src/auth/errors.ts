/** A short message for a failed Cognito call. Never shows raw service text. */
export function authErrorMessage(error: unknown): string {
  const name = error instanceof Error ? error.name : "";
  switch (name) {
    case "NotAuthorizedException":
    case "UserNotFoundException":
      return "Incorrect email or password.";
    case "InvalidPasswordException":
    case "InvalidParameterException":
      return "That password does not meet the rules. Use at least 12 characters with upper and lower case letters, a number and a symbol.";
    case "LimitExceededException":
    case "TooManyRequestsException":
      return "Too many attempts. Wait a few minutes and try again.";
    case "NetworkError":
      return "Cannot reach the sign-in service. Check your connection and try again.";
    default:
      return "Could not sign in. Try again.";
  }
}
