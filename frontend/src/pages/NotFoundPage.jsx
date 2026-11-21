import { Link } from "react-router-dom";
import Header from "../components/Header.jsx";

export default function NotFoundPage() {
  return (
    <main className="page page-narrow">
      <Header />
      <h1>Page not found</h1>
      <p className="muted">There's no page at this address.</p>
      <p>
        <Link to="/">Find your center</Link> · <Link to="/admin/login">Admin login</Link>
      </p>
    </main>
  );
}
