"use client";

import type {
  ConnectionProfileSummary,
  ConnectionVerificationResult
} from "@/lib/product-api/types";

interface ConnectionProfileCanvasProps {
  connectionProfile: ConnectionProfileSummary;
  verificationResult: ConnectionVerificationResult | null;
  isVerifying: boolean;
  isDiscovering: boolean;
  verificationErrorMessage: string | null;
  onVerify: (connectionProfileId: string) => void;
  onDiscoverGraph: (connectionProfileId: string) => void;
  /** How many graph profiles this connection already has. Zero means the
   * database cannot yet be analysed or selected in the banner, which is not
   * otherwise visible from here. */
  graphProfileCount: number;
}

export function ConnectionProfileCanvas({
  connectionProfile,
  verificationResult,
  isVerifying,
  isDiscovering,
  verificationErrorMessage,
  onVerify,
  onDiscoverGraph,
  graphProfileCount
}: ConnectionProfileCanvasProps) {
  const secretRefKeys = Object.keys(connectionProfile.secretRefs);

  return (
    <section className="connection-profile-canvas" aria-label="Connection profile">
      <header>
        <div>
          <p className="muted">{connectionProfile.deploymentMode}</p>
          <h3>{connectionProfile.name}</h3>
        </div>
        <span>{connectionProfile.lastVerificationStatus}</span>
      </header>

      <section className="connection-profile-card">
        <div className="connection-profile-card-header">
          <h4>Connection Details</h4>
          <button data-hint="Check that the database can be reached with these credentials."
            className="primary-button"
            type="button"
            disabled={isVerifying}
            onClick={() => onVerify(connectionProfile.connectionProfileId)}
          >
            {isVerifying ? "Verifying..." : "Verify connection"}
          </button>
          <button data-hint="Read the database's graphs and collections, so that one can be analyzed."
            className="secondary-button"
            type="button"
            disabled={isDiscovering}
            onClick={() => onDiscoverGraph(connectionProfile.connectionProfileId)}
          >
            {isDiscovering ? "Discovering..." : "Discover graph"}
          </button>
        </div>
        {/* Selecting a connection does not switch what the workspace analyses —
            only a graph profile can, via the banner dropdown. With none
            discovered, this database simply does not appear there, and nothing
            said why. State the missing step rather than leaving it inferred. */}
        {graphProfileCount === 0 ? (
          <p className="muted" role="note">
            Discover a graph to analyze this database.
          </p>
        ) : (
          <p className="muted">
            {graphProfileCount} graph{graphProfileCount === 1 ? "" : "s"} found. Choose which one
            to analyze at the top of the page.
          </p>
        )}
        <dl className="detail-list">
          <div>
            <dt>Endpoint</dt>
            <dd>{connectionProfile.endpoint}</dd>
          </div>
          <div>
            <dt>Database</dt>
            <dd>{connectionProfile.database}</dd>
          </div>
          <div>
            <dt>Username</dt>
            <dd>{connectionProfile.username}</dd>
          </div>
          <div>
            <dt>Verify SSL</dt>
            <dd>{connectionProfile.verifySsl ? "Yes" : "No"}</dd>
          </div>
        </dl>
      </section>

      <section className="connection-profile-card">
        <h4>Credentials</h4>
        {secretRefKeys.length > 0 ? (
          <ul>
            {secretRefKeys.map((key) => (
              <li key={key}>
                {key}: {connectionProfile.secretRefs[key].kind}/
                {connectionProfile.secretRefs[key].ref}
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">No credential references have been configured.</p>
        )}
      </section>

      <section className="connection-profile-card">
        <h4>Verification</h4>
        <dl className="detail-list">
          <div>
            <dt>Status</dt>
            <dd>{verificationResult?.status ?? connectionProfile.lastVerificationStatus}</dd>
          </div>
          <div>
            <dt>Last verified</dt>
            <dd>{verificationResult?.verifiedAt ?? connectionProfile.lastVerifiedAt ?? "Never"}</dd>
          </div>
          <div>
            <dt>Message</dt>
            <dd>
              {verificationErrorMessage ??
                verificationResult?.errorMessage ??
                "No verification message."}
            </dd>
          </div>
          {verificationResult?.gaeStatus ? (
            <div>
              <dt>GAE Access</dt>
              <dd>
                {verificationResult.gaeStatus.status}
                {verificationResult.gaeStatus.message
                  ? ` — ${verificationResult.gaeStatus.message}`
                  : ""}
              </dd>
            </div>
          ) : null}
        </dl>
      </section>
    </section>
  );
}
