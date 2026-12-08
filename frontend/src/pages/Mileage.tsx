import { useState } from 'react'
import { get } from '../api'
import { useFetch } from '../useFetch'

const PER = ['lifetime', 'season', 'test', 'run'] as const

function Table({ subject, per }: { subject: 'vehicles' | 'drivers'; per: string }) {
  const [rows] = useFetch(() => get(`/mileage/${subject}`, { per }), [subject, per])
  const max = Math.max(1, ...(rows ?? []).map(r => Number(r.distance_km)))
  const groupKey = per === 'lifetime' ? null : `${per}_id`
  return (
    <table>
      <thead><tr><th>{subject === 'vehicles' ? 'Vehicle' : 'Driver'}</th>{groupKey && <th>{per}</th>}
        <th className="n">Laps</th><th className="n">Distance</th><th className="bar"></th></tr></thead>
      <tbody>{rows?.map((r, i) => (
        <tr key={i}><td>{r.name}</td>{groupKey && <td>#{r[groupKey]}</td>}
          <td className="n">{r.laps}</td><td className="n strong">{Number(r.distance_km).toFixed(2)} km</td>
          <td className="bar"><span style={{ width: `${(100 * r.distance_km) / max}%` }} /></td></tr>
      ))}</tbody>
    </table>
  )
}

export default function Mileage() {
  const [per, setPer] = useState<string>('lifetime')
  const [sets] = useFetch(() => get('/tire-sets'), [])
  return (
    <>
      <h1>Mileage</h1>
      <p className="lead">Computed from recorded laps × verified layout length. Nothing here is typed by hand.</p>
      <div className="segmented">{PER.map(p => (
        <button key={p} className={p === per ? 'on' : ''} onClick={() => setPer(p)}>per {p}</button>
      ))}</div>
      <div className="two">
        <section><h2>Vehicles</h2><Table subject="vehicles" per={per} /></section>
        <section><h2>Drivers</h2><Table subject="drivers" per={per} /></section>
      </div>
      <h2>Tyre sets</h2>
      <table>
        <thead><tr><th>Set</th><th>Compound</th><th>Serials (FL · FR · RL · RR)</th><th className="n">Distance</th></tr></thead>
        <tbody>{sets?.map(s => (
          <tr key={s.tire_set_id}><td>{s.label}</td><td>{s.compound}</td>
            <td><code>{['FL', 'FR', 'RL', 'RR'].map(c => s.tires?.[c]).join(' · ')}</code></td>
            <td className="n strong">{Number(s.distance_km).toFixed(2)} km</td></tr>
        ))}</tbody>
      </table>
    </>
  )
}
