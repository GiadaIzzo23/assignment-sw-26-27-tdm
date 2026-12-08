import { useState } from 'react'
import { Link } from 'react-router-dom'
import { get, type Row } from '../api'
import { clock, day, lap } from '../format'
import { useFetch } from '../useFetch'

export default function SetupStory() {
  const [vehicles] = useFetch(() => get('/vehicles'), [])
  const [picked, setVehicle] = useState('')
  const vehicle = picked || String(vehicles?.at(-1)?.vehicle_id ?? '')  // newest car by default
  const [story, error] = useFetch(
    () => (vehicle ? get(`/vehicles/${vehicle}/setup-story`) : Promise.resolve([])), [vehicle])

  return (
    <>
      <h1>Setup story</h1>
      <p className="lead">Every run of a vehicle in time order: which setup it used, what changed from the run before, and why.</p>
      <label className="inline">Vehicle
        <select value={vehicle} onChange={e => setVehicle(e.target.value)}>
          {vehicles?.map(v => <option key={v.vehicle_id} value={v.vehicle_id}>{v.code} · {v.name}</option>)}
        </select>
      </label>
      {error && <p className="error">{error}</p>}
      <ol className="timeline">
        {story?.map((r: Row) => (
          <li key={r.run_id} className={r.changes.length ? 'changed' : ''}>
            <div className="when">{day(r.test_date)}<small>{clock(r.started_at)}</small></div>
            <div>
              <Link to={`/runs/${r.run_id}`}>Run {r.seq}</Link> · {r.layout} · {r.driver}
              <span className="muted"> · setup #{r.setup_id} · best {lap(r.best_lap_ms)}</span>
              {r.changes.length > 0 && (
                <div className="change">
                  <em>{r.changes[0].reason}</em>
                  {r.changes.map((c: Row, i: number) => (
                    <span key={i} className="chip">{c.parameter}{c.corner ? ` ${c.corner}` : ''} {Number(c.old_value)} → {Number(c.new_value)} {c.unit}</span>
                  ))}
                </div>
              )}
            </div>
          </li>
        ))}
      </ol>
    </>
  )
}
