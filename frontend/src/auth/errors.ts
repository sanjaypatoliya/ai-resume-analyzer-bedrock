/** A short message for a failed Cognito call. Never shows raw service text. */
export function authErrorMessage(error: unknown, fallback = "Could not sign in. Try again."): string {
  const name = error instanceof Error ? error.name : "";
  switch (name) {
    case "NotAuthorizedException":
    case "UserNotFoundException":
      return "Incorrect email or password.";
    case "CodeMismatchException":
      return "That code is not right. Check the email and try again.";
    case "ExpiredCodeException":
      return "That code has expired. Go back and ask for a new one.";
    case "InvalidPasswordException":
    case "InvalidParameterException":
      return "That password does not meet the rules. Use at least 12 characters with upper and lower case letters, a number and a symbol.";
    case "LimitExceededException":
    case "TooManyRequestsException":
      return "Too many attempts. Wait a few minutes and try again.";
    case "NetworkError":
      return "Cannot reach the sign-in service. Check your connection and try again.";
    default:
      return fallback;
  }
}
