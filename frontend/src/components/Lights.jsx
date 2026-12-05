// Five start lights. "red" = lighting up one by one (connecting), "green" = connected.
export default function Lights({ state, small = false }) {
  const label = state === 'green' ? 'Connected' : 'Connecting'
  return (
    <span className={`lights lights-${state} ${small ? 'lights-small' : ''}`} role="img" aria-label={label} title={label}>
      {[0, 1, 2, 3, 4].map((i) => (
        <span key={i} className="light" style={{ animationDelay: `${i * 0.4}s` }} />
      ))}
    </span>
  )
}
