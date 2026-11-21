import { Link } from "react-router-dom";
import ThemeToggle from "./ThemeToggle.jsx";

export default function Header({ onLogout, home = "/" }) {
  return (
    <header className="header">
      <Link to={home} className="wordmark" aria-label="SeatWise home">
        SeatWise<span className="wordmark-dot">.</span>
      </Link>
      <div className="header-right">
        <ThemeToggle />
        {onLogout && (
          <button type="button" className="btn small" onClick={onLogout}>
            Log out
          </button>
        )}
      </div>
    </header>
  );
}
