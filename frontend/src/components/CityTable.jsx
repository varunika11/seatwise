function Status({ city }) {
  if (city.students === 0) return <span className="badge muted">No students</span>;
  if (city.centers === 0) return <span className="badge badge-warning"><span aria-hidden="true">! </span>No centers</span>;
  if (!city.feasible) return <span className="badge badge-warning"><span aria-hidden="true">! </span>Short of seats</span>;
  return <span className="badge badge-ok"><span aria-hidden="true">✓ </span>Enough seats</span>;
}

export default function CityTable({ summary }) {
  if (!summary.cities.length) {
    return <p className="muted">Upload centers and students to start.</p>;
  }
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr><th>City</th><th className="num">Students</th><th className="num">Centers</th><th className="num">Seats</th><th>Status</th></tr>
        </thead>
        <tbody>
          {summary.cities.map((c) => (
            <tr key={c.city}>
              <td>{c.city}</td>
              <td className="num">{c.students}</td>
              <td className="num">{c.centers}</td>
              <td className="num">{c.seats}</td>
              <td><Status city={c} /></td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <td>Total</td>
            <td className="num">{summary.total_students}</td>
            <td className="num">{summary.total_centers}</td>
            <td className="num">{summary.total_seats}</td>
            <td />
          </tr>
        </tfoot>
      </table>
    </div>
  );
}
