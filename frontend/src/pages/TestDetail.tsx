import { Link, useParams } from 'react-router-dom'
import { get, type Row } from '../api'
import { clock, day, km, lap, num } from '../format'
import { useFetch } from '../useFetch'

export default function TestDetail() {
  const { id } = useParams()
  const [t, error] = useFetch(() => get<Row>(`/tests/${id}`), [id])
  if (error) return <p className="error">{error}</p>
  if (!t) return <p>Loading…</p>

  const runById = Object.fromEntries(t.runs.map((r: Row) => [r.run_id, r]))
  const planById = Object.fromEntries(t.planned_runs.map((p: Row) => [p.planned_run_id, p]))

  return (
    <>
      <p className="crumbs"><Link to="/tests">Tests</Link> / {day(t.test_date)}</p>
      <h1>{t.vehicle} at {t.location} <span className={`status ${t.status}`}>{t.status.replace('_', ' ')}</span></h1>
      <div className="cards">
        <div><small>Date</small>{day(t.test_date)}</div>
        <div><small>Season</small>{t.season}</div>
        <div><small>Runs</small>{t.runs.length}</div>
        <div><small>Distance</small>{km(t.distance_km)}</div>
      </div>
      <div className="two">
        <section><h2>Objectives</h2>
          <ul>{t.objectives.map((o: Row) => <li key={o.objective_id}>P{o.priority} · {o.title}</li>)}</ul>
        </section>
        <section><h2>Engineering notes</h2>
          <p><strong>Problems.</strong> {t.problems ?? 'None recorded.'}</p>
          <p><strong>Conclusions.</strong> {t.conclusions ?? 'Not written yet.'}</p>
        </section>
      </div>

      <h2>Plan vs. execution</h2>
      <table>
        <thead><tr><th>Plan</th><th>Planned driver</th><th>Layout</th><th className="n">Exp. laps</th>
          <th>Outcome</th><th>Actual run</th><th>Actual driver</th><th className="n">Laps</th></tr></thead>
        <tbody>
          {t.plan_vs_actual.map((p: Row, i: number) => {
            const plan = planById[p.planned_run_id]; const run = runById[p.run_id]
            return (
              <tr key={i}>
                <td>{plan ? `#${plan.seq} · ${plan.planned_start?.slice(0, 5) ?? ''}` : '–'}</td>
                <td>{plan?.driver ?? '–'}</td>
                <td>{plan?.layout ?? run?.layout}</td>
                <td className="n">{plan?.expected_laps ?? '–'}</td>
                <td><span className={`outcome ${p.outcome}`}>{p.outcome.replace('_', ' ')}</span></td>
                <td>{run ? <Link to={`/runs/${run.run_id}`}>Run {run.seq} · {clock(run.started_at)}</Link> : '–'}</td>
                <td className={plan && run && plan.driver_id !== run.driver_id ? 'diff' : ''}>{run?.driver ?? '–'}</td>
                <td className="n">{run ? run.laps_completed : '–'}</td>
              </tr>
            )
          })}
        </tbody>
      </table>

      <h2>Runs</h2>
      <table>
        <thead><tr><th>Run</th><th>Start</th><th>Driver</th><th>Layout</th><th>Tyres</th>
          <th className="n">Amb.</th><th className="n">Asph.</th><th className="n">Distance</th><th className="n">Best lap</th></tr></thead>
        <tbody>
          {t.runs.map((r: Row) => (
            <tr key={r.run_id} className={r.status === 'aborted' ? 'muted' : ''}>
              <td><Link to={`/runs/${r.run_id}`}>Run {r.seq}</Link>{r.status === 'aborted' && <span className="tag">aborted</span>}</td>
              <td>{clock(r.started_at)}</td><td>{r.driver}</td><td>{r.layout}</td>
              <td>{r.tire_set ?? '–'}</td>
              <td className="n">{num(r.ambient_temp_c)}</td><td className="n">{num(r.asphalt_temp_c)}</td>
              <td className="n">{km(r.distance_m / 1000)}</td><td className="n strong">{lap(r.best_lap_ms)}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="two">
        <section><h2>Stations</h2>
          <table><tbody>
            {t.stations.map((s: Row, i: number) => (
              <tr key={i}><td>{s.station}</td><td>{s.role}</td><td>{s.person}</td><td className="muted">{s.position_note ?? ''}</td></tr>
            ))}
          </tbody></table>
        </section>
        <section><h2>Log files</h2>
          <table><tbody>
            {t.files.map((f: Row) => (
              <tr key={f.file_id}><td><code>{f.file_name}</code></td><td>{f.kind}</td>
                <td className="n">{(f.size_bytes / 1e6).toFixed(0)} MB</td>
                <td className="clip muted" title={f.storage_uri}>{f.storage_uri}</td></tr>
            ))}
          </tbody></table>
        </section>
      </div>
    </>
  )
}
