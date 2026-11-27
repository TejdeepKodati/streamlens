export function Footer() {
  return (
    <footer className="workbench-footer">
      <div className="footer-inner">
        <span>StreamLens · Statistical &amp; ML Telemetry Workbench</span>
        <a
          href="https://github.com/TejdeepKodati/streamlens"
          target="_blank"
          rel="noopener noreferrer"
          className="footer-credit-link"
        >
          made with <span className="footer-heart" aria-hidden="true">{'\u2665'}</span> by Tejdeep
        </a>
      </div>
    </footer>
  )
}
