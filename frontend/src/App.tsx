import { NavLink, Route, Routes } from 'react-router-dom'
import Mileage from './pages/Mileage'
import RunDetail from './pages/RunDetail'
import RunSearch from './pages/RunSearch'
import SetupStory from './pages/SetupStory'
import TestDetail from './pages/TestDetail'
import Tests from './pages/Tests'

export default function App() {
  return (
    <>
      <header className="topbar">
        <span className="brand">TDM<small>Test Data Manager</small></span>
        <nav>
          <NavLink to="/" end>Run search</NavLink>
          <NavLink to="/tests">Tests</NavLink>
          <NavLink to="/setup-story">Setup story</NavLink>
          <NavLink to="/mileage">Mileage</NavLink>
          <a href="/docs" target="_blank" rel="noreferrer">API ↗</a>
        </nav>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<RunSearch />} />
          <Route path="/tests" element={<Tests />} />
          <Route path="/tests/:id" element={<TestDetail />} />
          <Route path="/runs/:id" element={<RunDetail />} />
          <Route path="/setup-story" element={<SetupStory />} />
          <Route path="/mileage" element={<Mileage />} />
        </Routes>
      </main>
    </>
  )
}
