// JAGP Diwan wordmark (public/logo-mark.svg) with a small "JAGP 2027" next to it.
export default function Logo({ big = false }) {
  return (
    <span className={`logo ${big ? 'logo-big' : ''}`}>
      <img className="logo-mark" src="/logo-mark.svg" alt="Diwan" />
      <span className="logo-jagp">JAGP 2027</span>
    </span>
  )
}
