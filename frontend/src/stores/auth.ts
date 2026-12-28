import { create } from "zustand";

import { loginRequest, logoutRequest, restoreSession } from "@/services/api";
import { registerSessionHandlers } from "@/services/session";
import type { AuthResponse, MembershipSummary, UserMe } from "@/types/api";

type AuthStatus = "loading" | "authenticated" | "anonymous";

interface AuthState {
  status: AuthStatus;
  user: UserMe | null;
  memberships: MembershipSummary[];
  activeCompanyId: string | null;
  permissions: string[];
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  restore: () => Promise<void>;
}

function profileFrom(auth: AuthResponse) {
  return {
    status: "authenticated" as const,
    user: auth.user,
    memberships: auth.memberships,
    activeCompanyId: auth.active_company_id,
    permissions: auth.permissions,
  };
}

const anonymousProfile = {
  status: "anonymous" as const,
  user: null,
  memberships: [],
  activeCompanyId: null,
  permissions: [],
};

let restorePromise: Promise<void> | null = null;

export const useAuthStore = create<AuthState>((set) => ({
  status: "loading",
  user: null,
  memberships: [],
  activeCompanyId: null,
  permissions: [],

  // saveSession notifies the session handler below, which stores the profile.
  login: async (email, password) => {
    await loginRequest(email, password);
  },

  logout: async () => {
    await logoutRequest();
    set(anonymousProfile);
  },

  restore: () => {
    if (!restorePromise) {
      restorePromise = (async () => {
        const auth = await restoreSession();
        // A restored session notifies the handler below; only a miss needs a set.
        if (!auth) {
          set(anonymousProfile);
        }
      })().finally(() => {
        restorePromise = null;
      });
    }
    return restorePromise;
  },
}));

registerSessionHandlers({
  onSession: (auth) => {
    useAuthStore.setState(profileFrom(auth));
  },
  onUnauthorized: () => {
    useAuthStore.setState(anonymousProfile);
  },
});
