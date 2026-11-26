import { createContext, useState, useEffect } from "react";
import { logoutUser, refreshAuthToken } from "@/lib/api";

export const AuthContext = createContext({
  token: null as string | null,
  role: null as string | null,
  login: (token: string, refreshToken?: string, role?: string, email?: string, username?: string) => {},
  logout: () => {},
  updateRole: (role: string) => {},
});

function parseJwtRole(token: string | null): string | null {
  if (!token) return null;
  try {
    const parts = token.split(".");
    if (parts.length !== 3) return null;
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const payload = JSON.parse(atob(base64));
    return typeof payload?.role === "string" ? payload.role : null;
  } catch {
    return null;
  }
}

function clearAuthStorage() {
  localStorage.removeItem("travelmate_token");
  localStorage.removeItem("access_token");
  localStorage.removeItem("travelmate_refresh_token");
  localStorage.removeItem("travelmate_role");
  localStorage.removeItem("travelmate_email");
  localStorage.removeItem("travelmate_username");
}

export const AuthProvider = ({ children }: any) => {
  const [token, setToken] = useState<string | null>(() => {
    return localStorage.getItem("travelmate_token") || localStorage.getItem("access_token");
  });
  const [role, setRole] = useState<string | null>(() => {
    const storedRole = localStorage.getItem("travelmate_role");
    if (storedRole) return storedRole;
    const storedToken = localStorage.getItem("travelmate_token") || localStorage.getItem("access_token");
    return parseJwtRole(storedToken);
  });

  useEffect(() => {
    const stored = localStorage.getItem("travelmate_token") || localStorage.getItem("access_token");
    if (stored !== token) setToken(stored);
    const storedRole = localStorage.getItem("travelmate_role") || parseJwtRole(stored);
    if (storedRole !== role) setRole(storedRole);
  }, [token, role]);

  const login = (
    newToken: string,
    refreshToken?: string,
    userRole?: string,
    email?: string,
    username?: string
  ) => {
    clearAuthStorage();
    localStorage.setItem("travelmate_token", newToken);
    if (refreshToken) {
      localStorage.setItem("travelmate_refresh_token", refreshToken);
    }
    const resolvedRole = userRole || parseJwtRole(newToken);
    if (resolvedRole) {
      localStorage.setItem("travelmate_role", resolvedRole);
      setRole(resolvedRole);
    } else {
      setRole(null);
    }
    if (email) {
      localStorage.setItem("travelmate_email", email);
    }
    if (username) {
      localStorage.setItem("travelmate_username", username);
    }
    setToken(newToken);
  };

  const updateRole = (newRole: string) => {
    localStorage.setItem("travelmate_role", newRole);
    setRole(newRole);
  };

  const logout = () => {
    const refreshToken = localStorage.getItem("travelmate_refresh_token");

    // Best-effort server-side revocation -- logout should still succeed
    // locally even if this request fails (e.g. offline).
    if (refreshToken) {
      logoutUser(refreshToken);
    }

    clearAuthStorage();
    setToken(null);
    setRole(null);
    window.location.href = "/";
  };

  return (
    <AuthContext.Provider value={{ token, role, login, logout, updateRole }}>
      {children}
    </AuthContext.Provider>
  );
};

/**
 * Exchanges the stored refresh token for a new access token. Returns the
 * new access token, or null if the refresh token is missing/invalid (in
 * which case the caller should treat the user as logged out).
 */
export async function refreshAccessToken(): Promise<string | null> {
  const refreshToken = localStorage.getItem("travelmate_refresh_token");
  if (!refreshToken) return null;

  try {
    const data = await refreshAuthToken(refreshToken);
    const newAccessToken = data?.token || data?.access_token;
    if (newAccessToken) {
      localStorage.setItem("travelmate_token", newAccessToken);
      return newAccessToken;
    }
    clearAuthStorage();
    return null;
  } catch {
    clearAuthStorage();
    return null;
  }
}
