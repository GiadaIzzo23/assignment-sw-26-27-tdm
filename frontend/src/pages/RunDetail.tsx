import { Link, useParams } from 'react-router-dom'
import { get, type Row } from '../api'
import { clock, day, km, lap, num } from '../format'
import { useFetch } from '../useFetch'

const CORNERS = ['FL', 'FR', 'RL', 'RR']

/** Four tyres seen from above, each with outer/centre/inner temperatures and pressure. */
function TyreCar({ readings }: { readings: Row[] }) {
  const by = Object.fromEntries(readings.map(r => [r.corner, r]))
  const zone = (t: number) => `hsl(${Math.max(0, 220 - t * 2.6)} 70% 55%)`
  const tyre = (c: string) => {
    const r = by[c]; if (!r) return <div className="tyre empty">{c}</div>
    const zones = c.endsWith('L') ? [r.temp_outer_c, r.temp_center_c, r.temp_inner_c]
                                  : [r.temp_inner_c, r.temp_center_c, r.temp_outer_c]
    return (
      <div className="tyre">
        <div className="zones">{zones.map((t, i) => <span key={i} style={{ background: zone(t) }}>{num(t, '', 0)}</span>)}</div>
        <small>{c} · {num(r.pressure_kpa, 'kPa', 0)}</small>
      </div>
    )
  }
  return <div className="car">{CORNERS.map(c => <div key={c}>{tyre(c)}</div>)}</div>
}

/** One row per parameter, one column per corner: how engineers read a setup sheet. */
function SetupTable({ values, changed }: { values: Row[]; changed: Row[] }) {
  const rows = new Map<string, Row>()
  for (const v of values) {
    const row = rows.get(v.code) ?? { ...v, cells: {} as Record<string, number> }
    row.cells[v.corner ?? 'vehicle'] = Number(v.value)
    rows.set(v.code, row)
  }
  const isChanged = (code: string, corner: string) =>
    changed.some(c => c.parameter === code && (c.corner ?? 'vehicle') === corner)
  return (
    <table className="setup">
      <thead><tr><th>Category</th><th>Parameter</th><th>Unit</th>
        {['vehicle', ...CORNERS].map(c => <th key={c} className="n">{c}</th>)}</tr></thead>
      <tbody>{[...rows.values()].map(r => (
        <tr key={r.code}><td className="muted">{r.category}</td><td>{r.label}</td><td className="muted">{r.unit}</td>
          {['vehicle', ...CORNERS].map(c => (
            <td key={c} className={`n ${isChanged(r.code, c) ? 'diff' : ''}`}>{r.cells[c] ?? ''}</td>
          ))}</tr>
      ))}</tbody>
    </table>
  )
}

export default function RunDetail() {
  const { id } = useParams()
  const [r, error] = useFetch(() => get<Row>(`/runs/${id}`), [id])
  if (error) return <p className="error">{error}</p>
  if (!r) return <p>Loading…</p>
  const best = Math.min(...r.laps.filter((l: Row) => l.is_valid).map((l: Row) => l.total_time_ms))

  return (
    <>
      <p className="crumbs"><Link to={`/tests/${r.test_id}`}>{r.vehicle} · {day(r.test_date)}</Link> / Run {r.seq}</p>
      <h1>Run {r.seq}: {r.layout} <span className="tag">{r.activity}</span></h1>
      <div className="cards">
        <div><small>Driver</small>{r.driver}</div>
        <div><small>Start</small>{clock(r.started_at)}</div>
        <div><small>Tyres</small>{r.compound ? `${r.compound} · ${r.tire_set}` : '–'}</div>
        <div><small>Ambient / asphalt</small>{num(r.ambient_temp_c, '°C')} / {num(r.asphalt_temp_c, '°C')}</div>
        <div><small>Distance</small>{km(r.distance_m / 1000)}</div>
        <div><small>Best lap</small><strong>{lap(r.best_lap_ms)}</strong></div>
      </div>

      <div className="two">
        <section><h2>Laps</h2>
          <table>
            <thead><tr><th>Lap</th><th className="n">Time</th><th className="n">Penalty</th><th className="n">Total</th><th></th></tr></thead>
            <tbody>{r.laps.map((l: Row) => (
              <tr key={l.lap_number} className={!l.is_valid ? 'muted' : l.total_time_ms === best ? 'best' : ''}>
                <td>{l.lap_number}</td><td className="n">{lap(l.lap_time_ms)}</td>
                <td className="n">{l.penalty_ms ? `+${l.penalty_ms / 1000} s` : ''}</td>
                <td className="n strong">{lap(l.total_time_ms)}</td>
                <td>{!l.is_valid ? 'invalid' : l.total_time_ms === best ? 'best' : ''}</td>
              </tr>))}
            </tbody>
          </table>
        </section>
        <section><h2>Tyres</h2>
          {r.measurements.length === 0 && <p className="muted">No measurements.</p>}
          {r.measurements.map((m: Row) => (
            <div key={m.phase}><h3>{m.phase}-run · {clock(m.measured_at)}</h3><TyreCar readings={m.tires ?? []} /></div>
          ))}
        </section>
      </div>

      <h2>Setup <small className="muted">snapshot #{r.setup_id}</small></h2>
      {r.setup_changes.length > 0 && (
        <div className="changes">
          <strong>Changed since the previous run:</strong> {r.setup_changes[0].reason}
          <ul>{r.setup_changes.map((c: Row, i: number) => (
            <li key={i}>{c.parameter}{c.corner ? ` ${c.corner}` : ''}: {Number(c.old_value)} → <b>{Number(c.new_value)}</b> {c.unit}</li>
          ))}</ul>
        </div>
      )}
      {r.setup.length === 0
        ? <p className="muted">Setup not recorded (imported from a legacy sheet).</p>
        : <SetupTable values={r.setup} changed={r.setup_changes} />}
    </>
  )
}
