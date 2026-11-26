import { useContext } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { AuthContext } from "./AuthContext";

interface RequireAuthProps {
  children: React.ReactNode;
  /** Optional role(s) the user must have. If omitted any authenticated user is allowed. */
  allowedRoles?: string[];
}

const RequireAuth = ({ children, allowedRoles }: RequireAuthProps) => {
  const { token, role } = useContext(AuthContext);
  const location = useLocation();

  if (!token) {
    const loginPath =
      allowedRoles?.includes("partner") ? "/partner/login" : "/login";
    return (
      <Navigate
        to={`${loginPath}?redirect=${encodeURIComponent(location.pathname)}`}
        replace
      />
    );
  }

  if (allowedRoles && allowedRoles.length > 0 && (!role || !allowedRoles.includes(role))) {
    // Authenticated but wrong role
    return <Navigate to="/" replace />;
  }

  return <>{children}</>;
};

export default RequireAuth;
