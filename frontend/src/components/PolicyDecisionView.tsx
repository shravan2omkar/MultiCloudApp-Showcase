import { describeDecision, decisionTone } from "../format";
import type { PolicyDecision } from "../types";
import { Alert, Badge } from "./ui";

export function PolicyDecisionView({ decision }: { decision: PolicyDecision }) {
  return (
    <div className="decision-view">
      <div className="decision-summary">
        <Badge tone={decisionTone(decision.status)}>{describeDecision(decision.status)}</Badge>
        <span className="muted small">Catalog {decision.catalog_version}</span>
      </div>

      {decision.allowed ? (
        <Alert tone="success" title="Policy check passed">
          The configuration is inside the server-side verified free-tier allowlist. Nothing is provisioned until you
          explicitly confirm on the next step, and the policy is re-checked again at confirmation time.
        </Alert>
      ) : (
        <Alert tone="danger" title="Provisioning blocked">
          This configuration is not allowed by the free-tier policy engine. No resources were requested. Adjust the
          highlighted fields and run the check again.
        </Alert>
      )}

      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Check</th>
              <th>Result</th>
              <th>Detail</th>
            </tr>
          </thead>
          <tbody>
            {decision.checks.map((check, index) => (
              <tr key={`${check.code}-${index}`} className={check.blocking ? "row-blocking" : ""}>
                <td className="mono">{check.code}</td>
                <td>
                  <Badge tone={check.blocking ? "danger" : check.status === "eligible" ? "ok" : "warn"}>
                    {check.blocking ? "Blocked" : check.status.replace(/_/g, " ")}
                  </Badge>
                </td>
                <td>{check.message}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {decision.warnings.length > 0 ? (
        <Alert tone="warning" title="Cost-protection notes">
          <ul className="list-tight">
            {decision.warnings.map((warning, index) => (
              <li key={index}>{warning}</li>
            ))}
          </ul>
        </Alert>
      ) : null}

      <details className="details-block">
        <summary>Normalized specification sent to the provider</summary>
        <pre>{JSON.stringify(decision.normalized_spec, null, 2)}</pre>
      </details>
    </div>
  );
}
