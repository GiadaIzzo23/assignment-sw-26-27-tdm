import { Link, useSearchParams } from 'react-router-dom'
import { get, type Row } from '../api'
import { day, km, lap, num } from '../format'
import { useFetch } from '../useFetch'

const ACTIVITIES = ['endurance', 'autocross', 'skidpad', 'acceleration', 'brake_test', 'free_practice']

type Catalog = { seasons: Row[]; vehicles: Row[]; drivers: Row[]; compounds: Row[]; locations: Row[]; params: Row[] }

async function loadCatalog(): Promise<Catalog> {
  const [seasons, vehicles, drivers, compounds, locations, params] = await Promise.all([
    get('/seasons'), get('/vehicles'), get('/drivers'), get('/tire-compounds'), get('/locations'),
    get('/setup-parameters'),
  ])
  return { seasons, vehicles, drivers, compounds, locations, params }
}

export default function RunSearch() {
  // Filters live in the URL, so a query can be bookmarked or shared with the team.
  const [params, setParams] = useSearchParams()
  const filters = Object.fromEntries(params)
  const [cat] = useFetch(loadCatalog, [])
  const [runs, error] = useFetch(() => get('/runs', filters), [params.toString()])

  const set = (k: string, v: string) => {
    const next = new URLSearchParams(params)
    if (v) next.set(k, v)
    else next.delete(k)
    setParams(next, { replace: true })
  }
  const select = (k: string, label: string, options: [string | number, string][]) => (
    <label>{label}
      <select value={filters[k] ?? ''} onChange={e => set(k, e.target.value)}>
        <option value="">Any</option>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </label>
  )
  const number = (k: string, label: string, placeholder = '') => (
    <label>{label}
      <input type="number" step="any" value={filters[k] ?? ''} placeholder={placeholder}
             onChange={e => set(k, e.target.value)} />
    </label>
  )
  const layouts = cat?.locations.flatMap(l => l.layouts.map((x: Row) => [x.layout_id, `${l.name} · ${x.name}`])) ?? []

  return (
    <>
      <h1>Historical run search</h1>
      <p className="lead">Combine any filters across tests, vehicles and seasons. Every value is SI; temperatures in °C.</p>
      <section className="filters">
        {select('season_id', 'Season', cat?.seasons.map(s => [s.season_id, s.name]) ?? [])}
        {select('vehicle_id', 'Vehicle', cat?.vehicles.map(v => [v.vehicle_id, v.code]) ?? [])}
        {select('driver_id', 'Driver', cat?.drivers.map(d => [d.driver_id, d.full_name]) ?? [])}
        {select('compound_id', 'Tyre compound', cat?.compounds.map(c => [c.compound_id, `${c.manufacturer} ${c.name}`]) ?? [])}
        {select('layout_id', 'Layout', layouts as [number, string][])}
        {select('activity', 'Activity', ACTIVITIES.map(a => [a, a.replace('_', ' ')]))}
        <fieldset><legend>Asphalt °C</legend>{number('asphalt_min_c', 'min')}{number('asphalt_max_c', 'max')}</fieldset>
        <fieldset><legend>Ambient °C</legend>{number('ambient_min_c', 'min')}{number('ambient_max_c', 'max')}</fieldset>
        <fieldset><legend>Test date</legend>
          <label>from<input type="date" value={filters.date_from ?? ''} onChange={e => set('date_from', e.target.value)} /></label>
          <label>to<input type="date" value={filters.date_to ?? ''} onChange={e => set('date_to', e.target.value)} /></label>
        </fieldset>
        <fieldset className="wide"><legend>Setup parameter</legend>
          {select('param', 'parameter', cat?.params.map(p => [p.code, `${p.label} (${p.unit})`]) ?? [])}
          {select('param_corner', 'corner', ['FL', 'FR', 'RL', 'RR'].map(c => [c, c]))}
          {number('param_min', 'min')}{number('param_max', 'max')}
        </fieldset>
        <button className="ghost" onClick={() => setParams({}, { replace: true })}>Clear filters</button>
      </section>

      {error && <p className="error">{error}</p>}
      <p className="count">{runs ? `${runs.length} run${runs.length === 1 ? '' : 's'}` : 'Loading…'}</p>
      <table>
        <thead><tr>
          <th>Date</th><th>Vehicle</th><th>Driver</th><th>Layout</th><th>Tyres</th>
          <th className="n">Amb.</th><th className="n">Asph.</th><th className="n">Laps</th>
          <th className="n">Distance</th><th className="n">Best lap</th><th></th>
        </tr></thead>
        <tbody>
          {runs?.map(r => (
            <tr key={r.run_id} className={r.status === 'aborted' ? 'muted' : ''}>
              <td><Link to={`/tests/${r.test_id}`}>{day(r.test_date)}</Link></td>
              <td>{r.vehicle}</td><td>{r.driver}</td>
              <td>{r.layout}<span className="tag">{r.activity}</span></td>
              <td>{r.compound ? `${r.compound} · ${r.tire_set}` : '–'}</td>
              <td className="n">{num(r.ambient_temp_c)}</td><td className="n">{num(r.asphalt_temp_c)}</td>
              <td className="n">{r.laps_completed}/{r.expected_laps ?? '–'}</td>
              <td className="n">{km(r.distance_m / 1000)}</td>
              <td className="n strong">{lap(r.best_lap_ms)}</td>
              <td><Link to={`/runs/${r.run_id}`}>Run {r.seq} →</Link></td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  )
}
