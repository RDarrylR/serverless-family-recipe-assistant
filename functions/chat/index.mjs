/**
 * Lambda streaming handler - relays AgentCore SSE responses through CloudFront.
 *
 * Auth flow: Browser --JWT--> CloudFront (WAF + OAC) --> Lambda Function URL --> AgentCore
 *
 * The viewer's JWT arrives in X-Forwarded-Authorization (CloudFront Function copies
 * it before OAC replaces Authorization with SigV4). We decode the JWT to extract
 * the user identity (sub claim) for AgentCore session scoping.
 *
 * Uses native Node.js crypto for SigV4 signing (no external dependencies).
 */

import { createHmac, createHash } from "node:crypto";

const {
  AGENTCORE_RUNTIME_ARN,
  AWS_REGION = "us-east-1",
  AWS_ACCESS_KEY_ID,
  AWS_SECRET_ACCESS_KEY,
  AWS_SESSION_TOKEN,
} = process.env;

// Only allow requests from the same CloudFront distribution or localhost dev server
const ALLOWED_ORIGINS = /^https:\/\/[a-z0-9]+\.cloudfront\.net$|^http:\/\/localhost(:\d+)?$/;

function corsHeaders(event) {
  const origin = event.headers?.origin || "";
  return {
    "Access-Control-Allow-Origin": ALLOWED_ORIGINS.test(origin) ? origin : "",
    "Access-Control-Allow-Headers": "Content-Type,Authorization,x-amz-content-sha256",
    "Access-Control-Allow-Methods": "POST,OPTIONS",
  };
}

// --- SigV4 signing (native crypto, no external deps) ---

function sha256(data) {
  return createHash("sha256").update(data).digest("hex");
}

function hmacSha256(key, data) {
  return createHmac("sha256", key).update(data).digest();
}

function getSignatureKey(secretKey, dateStamp, region, service) {
  let key = hmacSha256(`AWS4${secretKey}`, dateStamp);
  key = hmacSha256(key, region);
  key = hmacSha256(key, service);
  key = hmacSha256(key, "aws4_request");
  return key;
}

// URI-encode a path for SigV4 canonical request (encode each segment per RFC 3986)
function sigv4EncodePath(path) {
  return path
    .split("/")
    .map((segment) =>
      segment.replace(/[^A-Za-z0-9\-_.~]/g, (c) =>
        "%" + c.charCodeAt(0).toString(16).toUpperCase().padStart(2, "0")
      )
    )
    .join("/");
}

function signRequest(method, hostname, path, headers, body, service, region) {
  const now = new Date();
  const amzDate = now.toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");
  const dateStamp = amzDate.slice(0, 8);

  // Add required headers
  headers["host"] = hostname;
  headers["x-amz-date"] = amzDate;
  if (AWS_SESSION_TOKEN) {
    headers["x-amz-security-token"] = AWS_SESSION_TOKEN;
  }

  // Canonical headers (sorted, lowercase, trimmed values)
  const signedHeaderKeys = Object.keys(headers)
    .map((k) => k.toLowerCase())
    .sort();
  const canonicalHeaders = signedHeaderKeys
    .map((k) => `${k}:${(headers[k] || "").trim()}\n`)
    .join("");
  const signedHeaders = signedHeaderKeys.join(";");

  const payloadHash = sha256(body || "");

  // SigV4 requires URI-encoding the path for the canonical request
  const canonicalUri = sigv4EncodePath(path);

  const canonicalRequest = [
    method,
    canonicalUri,
    "", // query string (empty)
    canonicalHeaders,
    signedHeaders,
    payloadHash,
  ].join("\n");

  const credentialScope = `${dateStamp}/${region}/${service}/aws4_request`;
  const stringToSign = [
    "AWS4-HMAC-SHA256",
    amzDate,
    credentialScope,
    sha256(canonicalRequest),
  ].join("\n");

  const signingKey = getSignatureKey(
    AWS_SECRET_ACCESS_KEY,
    dateStamp,
    region,
    service
  );
  const signature = createHmac("sha256", signingKey)
    .update(stringToSign)
    .digest("hex");

  headers[
    "authorization"
  ] = `AWS4-HMAC-SHA256 Credential=${AWS_ACCESS_KEY_ID}/${credentialScope}, SignedHeaders=${signedHeaders}, Signature=${signature}`;

  return headers;
}

// --- JWT decode ---

function decodeJwtPayload(token) {
  const parts = token.split(".");
  if (parts.length !== 3) return {};
  try {
    return JSON.parse(Buffer.from(parts[1], "base64url").toString());
  } catch {
    return {};
  }
}

// --- AgentCore fetch with SigV4 ---

async function signedAgentCoreFetch(payload) {
  const hostname = `bedrock-agentcore.${AWS_REGION}.amazonaws.com`;
  const encodedArn = encodeURIComponent(AGENTCORE_RUNTIME_ARN);
  const path = `/runtimes/${encodedArn}/invocations`;

  const headers = {
    "content-type": "application/json",
    accept: "text/event-stream",
  };

  signRequest("POST", hostname, path, headers, payload, "bedrock-agentcore", AWS_REGION);

  return fetch(`https://${hostname}${path}`, {
    method: "POST",
    headers,
    body: payload,
  });
}

// --- Lambda handler ---

export const handler = awslambda.streamifyResponse(
  async (event, responseStream, _context) => {
    // CORS preflight
    if (event.requestContext?.http?.method === "OPTIONS") {
      responseStream = awslambda.HttpResponseStream.from(responseStream, {
        statusCode: 200,
        headers: corsHeaders(event),
      });
      responseStream.end();
      return;
    }

    // Extract JWT from X-Forwarded-Authorization (set by CloudFront Function)
    const authHeader = event.headers?.["x-forwarded-authorization"] || "";
    const token = authHeader.replace(/^Bearer\s+/i, "").trim();
    const claims = token ? decodeJwtPayload(token) : {};
    const actorId = claims.sub || "anonymous";

    // Parse body
    let rawBody = event.body || "{}";
    if (event.isBase64Encoded) {
      rawBody = Buffer.from(rawBody, "base64").toString();
    }

    let data;
    try {
      data = JSON.parse(rawBody);
    } catch {
      responseStream = awslambda.HttpResponseStream.from(responseStream, {
        statusCode: 400,
        headers: { ...corsHeaders(event), "Content-Type": "application/json" },
      });
      responseStream.write(JSON.stringify({ error: "Invalid JSON body" }));
      responseStream.end();
      return;
    }

    const message = data.message || "";
    let sessionId = data.session_id || "";

    if (!message) {
      responseStream = awslambda.HttpResponseStream.from(responseStream, {
        statusCode: 400,
        headers: { ...corsHeaders(event), "Content-Type": "application/json" },
      });
      responseStream.write(JSON.stringify({ error: "message is required" }));
      responseStream.end();
      return;
    }

    // Build session_id: {sub}_{uuid}
    if (sessionId && !sessionId.startsWith(actorId)) {
      sessionId = `${actorId}_${sessionId}`;
    } else if (!sessionId) {
      sessionId = actorId;
    }

    // Start SSE response
    responseStream = awslambda.HttpResponseStream.from(responseStream, {
      statusCode: 200,
      headers: {
        ...corsHeaders(event),
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
      },
    });

    try {
      const payload = JSON.stringify({
        prompt: message,
        session_id: sessionId,
        actor_id: actorId,
      });

      const response = await signedAgentCoreFetch(payload);

      if (!response.ok) {
        const errText = await response.text().catch(() => "");
        console.error(`AgentCore HTTP ${response.status}: ${errText}`);
        responseStream.write(
          `data: ${JSON.stringify({ error: `AgentCore error: HTTP ${response.status}` })}\n\n`
        );
        responseStream.end();
        return;
      }

      // Send keepalive SSE comments every 30s to prevent CloudFront from
      // dropping the connection during long tool executions (e.g. USDA API).
      // SSE comment lines (":") are ignored by EventSource clients.
      const keepalive = setInterval(() => {
        responseStream.write(": keepalive\n\n");
      }, 30000);

      try {
        // Relay SSE chunks from AgentCore directly to the client
        const reader = response.body.getReader();
        const decoder = new TextDecoder();

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          responseStream.write(decoder.decode(value, { stream: true }));
        }
      } finally {
        clearInterval(keepalive);
      }

      responseStream.end();
    } catch (err) {
      console.error("AgentCore invocation failed:", err);
      responseStream.write(
        `data: ${JSON.stringify({ error: "Agent invocation failed" })}\n\n`
      );
      responseStream.end();
    }
  }
);
