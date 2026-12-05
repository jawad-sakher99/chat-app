// Text logo placeholder ("JAGP" + "Diwan").
// shortcut: text only until the JAGP logo file arrives; then put an <img> here (one place).
export default function Logo({ big = false }) {
  return (
    <span className={`logo ${big ? 'logo-big' : ''}`}>
      <span className="logo-jagp">JAGP 2027</span>
      <span className="logo-name">Diwan</span>
    </span>
  )
}
