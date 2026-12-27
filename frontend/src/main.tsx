import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import { loadSession, saveSession } from "./api";
import { Complaint, Complaints } from "./pages/Complaints";
import { Dashboard } from "./pages/Dashboard";
import { Indicator, Indicators } from "./pages/Indicators";
import { Login } from "./pages/Login";
import { Monitoring } from "./pages/Monitoring";
import { NoticeEditor, Notices } from "./pages/Notices";
import { ReviewQueue } from "./pages/ReviewQueue";
import { Settings } from "./pages/Settings";
import { Upload } from "./pages/Upload";
import "./styles.css";

function App() {
  const [session, setSession] = useState(loadSession);
  if (!session)
    return (
      <Login
        onLogin={(next) => {
          saveSession(next);
          setSession(next);
        }}
      />
    );
  const admin = session.user.role === "admin";
  return (
    <BrowserRouter>
      <header>
        <strong>Cyber Patrolling</strong>
        <nav>
          <NavLink to="/">Dashboard</NavLink>
          <NavLink to="/upload">Upload</NavLink>
          <NavLink to="/complaints">Complaints</NavLink>
          <NavLink to="/indicators">Indicators</NavLink>
          <NavLink to="/review">Review</NavLink>
          <NavLink to="/notices">Notices</NavLink>
          <NavLink to="/monitoring">Monitoring</NavLink>
          {admin && <NavLink to="/settings">Settings</NavLink>}
        </nav>
        <span className="who">
          {session.user.username} ({session.user.role})
        </span>
        <button
          onClick={() => {
            saveSession(null);
            setSession(null);
          }}
        >
          Log out
        </button>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/upload" element={<Upload />} />
          <Route path="/complaints" element={<Complaints />} />
          <Route path="/complaints/:id" element={<Complaint />} />
          <Route path="/indicators" element={<Indicators />} />
          <Route path="/indicators/:id" element={<Indicator />} />
          <Route path="/review" element={<ReviewQueue />} />
          <Route path="/notices" element={<Notices />} />
          <Route path="/monitoring" element={<Monitoring />} />
          <Route path="/notices/:id" element={<NoticeEditor />} />
          {admin && <Route path="/settings" element={<Settings />} />}
          <Route path="*" element={<p>Page not found.</p>} />
        </Routes>
      </main>
    </BrowserRouter>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
