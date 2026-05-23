import { useEffect, useState } from "react";
import { Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { api } from "./api.js";
import Login from "./pages/Login.jsx";
import PatientList from "./pages/PatientList.jsx";
import PatientDetail from "./pages/PatientDetail.jsx";
import ImportPatient from "./pages/ImportPatient.jsx";

export default function App() {
  const [clinician, setClinician] = useState(null);
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();

  useEffect(() => {
    if (!api.getToken()) { setLoading(false); return; }
    api.me().then(setClinician).catch(() => api.setToken(null)).finally(() => setLoading(false));
  }, []);

  function handleLogout() {
    api.setToken(null);
    setClinician(null);
    navigate("/login");
  }

  if (loading) return <div className="loading">Loading…</div>;
  const authed = !!clinician;

  return (
    <div className="app">
      {authed && (
        <header className="topbar">
          <div className="brand">
            <span className="logo">⚕</span>
            <span>Interop EHR Dashboard</span>
          </div>
          <div className="user">
            <div>
              <div className="user-name">{clinician.name}</div>
              <div className="user-role">{clinician.role}</div>
            </div>
            <button onClick={handleLogout} className="btn-ghost">Sign out</button>
          </div>
        </header>
      )}
      <main>
        <Routes>
          <Route path="/login" element={authed ? <Navigate to="/" /> : <Login onLogin={setClinician} />} />
          <Route path="/" element={authed ? <PatientList /> : <Navigate to="/login" />} />
          <Route path="/import" element={authed ? <ImportPatient /> : <Navigate to="/login" />} />
          <Route path="/patient/:id" element={authed ? <PatientDetail /> : <Navigate to="/login" />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </main>
    </div>
  );
}
