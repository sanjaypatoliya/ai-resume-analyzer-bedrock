import { Amplify } from "aws-amplify";

export interface AuthSettings {
  userPoolId: string;
  userPoolClientId: string;
}

// Cognito pool IDs look like us-east-1_AbCdEf123
const POOL_ID = /^[a-z]{2}(-[a-z]+)+-\d_[A-Za-z0-9]+$/;

type Env = Record<string, string | boolean | undefined>;

/**
 * Sign-in settings from the build. They come from the Auth stack outputs
 * (UserPoolId and UserPoolClientId) and are public values, not secrets.
 * Returns null when they are missing or malformed, so the app can say sign-in is not set up.
 */
export function readAuthSettings(env: Env = import.meta.env): AuthSettings | null {
  const userPoolId = String(env.VITE_COGNITO_USER_POOL_ID ?? "").trim();
  const userPoolClientId = String(env.VITE_COGNITO_CLIENT_ID ?? "").trim();
  if (!POOL_ID.test(userPoolId) || !userPoolClientId) return null;
  return { userPoolId, userPoolClientId };
}

/** Configure Amplify for user pool sign-in only. Returns false when the settings are missing. */
export function configureAuth(env: Env = import.meta.env): boolean {
  const settings = readAuthSettings(env);
  if (!settings) return false;
  Amplify.configure({ Auth: { Cognito: settings } });
  return true;
}
