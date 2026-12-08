import { Link } from 'react-router-dom'
import { get } from '../api'
import { day, km } from '../format'
import { useFetch } from '../useFetch'

export default function Tests() {
  const [tests, error] = useFetch(() => get('/tests'), [])
  return (
    <>
      <h1>Tests</h1>
      {error && <p className="error">{error}</p>}
      <table>
        <thead><tr><th>Date</th><th>Season</th><th>Vehicle</th><th>Location</th><th>Status</th>
          <th className="n">Runs</th><th className="n">Distance</th><th>Problems</th></tr></thead>
        <tbody>
          {tests?.map(t => (
            <tr key={t.test_id}>
              <td><Link to={`/tests/${t.test_id}`}>{day(t.test_date)}</Link></td>
              <td>{t.season}</td><td>{t.vehicle}</td><td>{t.location}</td>
              <td><span className={`status ${t.status}`}>{t.status.replace('_', ' ')}</span></td>
              <td className="n">{t.runs}</td><td className="n">{km(t.distance_km)}</td>
              <td className="clip">{t.problems ?? ''}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  )
}
