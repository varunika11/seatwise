import { useEffect } from "react";
import { Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { SESSION_EXPIRED_EVENT } from "./api.js";
import DashboardPage from "./pages/DashboardPage.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import LookupPage from "./pages/LookupPage.jsx";
import NotFoundPage from "./pages/NotFoundPage.jsx";

export default function App() {
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    // Fired by api.js when an authorized request gets a 401 (token expired or invalid).
    function onExpired() {
      if (location.pathname !== "/admin/login") {
        navigate("/admin/login", { replace: true, state: { message: "Your session expired. Log in again." } });
      }
    }
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  }, [navigate, location.pathname]);

  return (
    <Routes>
      <Route path="/" element={<LookupPage />} />
      <Route path="/admin/login" element={<LoginPage />} />
      <Route path="/admin" element={<DashboardPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
