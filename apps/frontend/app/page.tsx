const API_URL = process.env.API_URL ?? "http://localhost:8000";

type Incident = {
  id: string;
  service_name: string;
  title: string;
  severity: string;
  status: string;
  summary: string | null;
  created_at: string;
};

async function getIncidents(): Promise<Incident[] | null> {
  try {
    const res = await fetch(`${API_URL}/incidents`, { cache: "no-store" });
    if (!res.ok) return null;
    return res.json();
  } catch {
    return null;
  }
}

export default async function Home() {
  const incidents = await getIncidents();

  return (
    <section>
      <h1>Incidents</h1>
      <p style={{ opacity: 0.6 }}>Reload the page to refresh.</p>
      {incidents === null && <p>Could not reach the API at {API_URL}. Is it running?</p>}
      {incidents !== null && incidents.length === 0 && <p>No incidents yet.</p>}
      {incidents !== null && incidents.length > 0 && (
        <table style={{ width: "100%", borderCollapse: "collapse" }}>
          <thead>
            <tr style={{ textAlign: "left", borderBottom: "1px solid #334155" }}>
              <th>Service</th>
              <th>Title</th>
              <th>Severity</th>
              <th>Status</th>
              <th>AI summary</th>
              <th>Created</th>
            </tr>
          </thead>
          <tbody>
            {incidents.map((i) => (
              <tr key={i.id} style={{ borderBottom: "1px solid #1e293b", verticalAlign: "top" }}>
                <td>{i.service_name}</td>
                <td>{i.title}</td>
                <td>{i.severity}</td>
                <td>{i.status}</td>
                <td>{i.summary ?? "-"}</td>
                <td>{new Date(i.created_at).toLocaleString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
