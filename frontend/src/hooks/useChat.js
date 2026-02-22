import { useState, useCallback, useRef, useEffect, useMemo } from 'react';

const AGENTCORE_INVOKE_URL = import.meta.env.VITE_AGENTCORE_INVOKE_URL;
const API_URL = import.meta.env.VITE_API_URL;

function generateUUID() {
    return self.crypto?.randomUUID?.() || ([1e7]+-1e3+-4e3+-8e3+-1e11).replace(/[018]/g, c => (c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (c / 4)))).toString(16));
}

function decodeJwtPayload(token) {
    const parts = token.split('.');
    if (parts.length !== 3) return {};
    const payload = parts[1].replace(/-/g, '+').replace(/_/g, '/');
    return JSON.parse(atob(payload));
}

async function sha256Hex(text) {
    const data = new TextEncoder().encode(text);
    const hash = await crypto.subtle.digest('SHA-256', data);
    return Array.from(new Uint8Array(hash)).map(b => b.toString(16).padStart(2, '0')).join('');
}

export default function useChat({ getIdToken, getCognitoIdToken, onMessage }) {
    const [status, setStatus] = useState('ready');
    const abortRef = useRef(null);
    const onMessageRef = useRef(onMessage);
    const conversationIdRef = useRef(() => {
        const key = 'chat_conversation_id';
        let id = sessionStorage.getItem(key);
        if (!id) {
            id = generateUUID();
            sessionStorage.setItem(key, id);
        }
        return id;
    });
    // Lazy init: call the function on first access, then cache the result
    if (typeof conversationIdRef.current === 'function') {
        conversationIdRef.current = conversationIdRef.current();
    }

    useEffect(() => {
        onMessageRef.current = onMessage;
    }, [onMessage]);

    const send = useCallback(async (message) => {
        if (status === 'streaming') return false;

        setStatus('streaming');
        onMessageRef.current?.({ type: 'typing' });

        const controller = new AbortController();
        abortRef.current = controller;

        /**
         * SSE streaming: consume an SSE stream and emit chunks to the UI.
         * Shared by both CloudFront (Lambda) and direct AgentCore paths.
         */
        async function consumeSSEStream(response) {
            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = '';
            let fullText = '';
            let emittedLen = 0;

            while (true) {
                const { done, value } = await reader.read();
                if (done) break;

                buffer += decoder.decode(value, { stream: true });
                const lines = buffer.split('\n');
                buffer = lines.pop(); // keep incomplete line in buffer

                for (const line of lines) {
                    if (!line.startsWith('data:')) continue;
                    const json = line.slice(5).trim();
                    if (!json || json === '[DONE]') continue;

                    try {
                        const parsed = JSON.parse(json);

                        if (parsed.tool_use) {
                            onMessageRef.current?.({ type: 'tool_use', tool_name: parsed.tool_use });
                            continue;
                        }

                        if (!parsed.chunk) continue;

                        fullText += parsed.chunk;

                        // Strip complete <thinking>...</thinking> blocks
                        let safe = fullText.replace(/<thinking[\s\S]*?<\/thinking>/g, '');

                        // Hold back partial opening tag at end (e.g. "<thin")
                        const lastLt = safe.lastIndexOf('<');
                        if (lastLt !== -1 && '<thinking'.startsWith(safe.slice(lastLt))) {
                            safe = safe.slice(0, lastLt);
                        }

                        // Hold back if there's an unclosed <thinking tag
                        const openIdx = safe.lastIndexOf('<thinking');
                        if (openIdx !== -1) {
                            safe = safe.slice(0, openIdx);
                        }

                        if (safe.length > emittedLen) {
                            onMessageRef.current?.({ type: 'chunk', content: safe.slice(emittedLen) });
                            emittedLen = safe.length;
                        }
                    } catch {
                        // skip malformed SSE data
                    }
                }
            }
        }

        /**
         * CloudFront mode: POST to CloudFront + Lambda Function URL, consume SSE stream.
         * Used when VITE_API_URL is set (CloudFront + Lambda + WAF).
         */
        async function doCloudFrontRequest(token) {
            const { sub } = decodeJwtPayload(token);
            const sessionId = `${sub}_${conversationIdRef.current}`;
            const body = JSON.stringify({ message, session_id: sessionId });

            // CloudFront OAC + Lambda Function URL requires x-amz-content-sha256
            // for POST requests (Lambda doesn't support unsigned payloads)
            const bodyHash = await sha256Hex(body);

            const response = await fetch(API_URL, {
                method: 'POST',
                headers: {
                    'Authorization': `Bearer ${token}`,
                    'Accept': 'text/event-stream',
                    'Content-Type': 'application/json',
                    'x-amz-content-sha256': bodyHash,
                },
                body,
                signal: controller.signal,
            });

            if (!response.ok) {
                const text = await response.text().catch(() => '');
                throw new Error(`HTTP ${response.status}: ${text || response.statusText}`);
            }

            await consumeSSEStream(response);
        }

        /**
         * Direct AgentCore mode: POST to AgentCore, consume SSE stream.
         * Used when VITE_AGENTCORE_INVOKE_URL is set (direct AgentCore access).
         */
        async function doAgentCoreRequest(token) {
            const { sub } = decodeJwtPayload(token);
            const sessionId = `${sub}_${conversationIdRef.current}`;

            const response = await fetch(AGENTCORE_INVOKE_URL, {
                method: 'POST',
                headers: {
                    'Authorization': `Bearer ${token}`,
                    'Accept': 'text/event-stream',
                    'Content-Type': 'application/json',
                    'X-Amzn-Bedrock-AgentCore-Runtime-Session-Id': sessionId,
                },
                body: JSON.stringify({ prompt: message, session_id: sessionId }),
                signal: controller.signal,
            });

            if (!response.ok) {
                const text = await response.text().catch(() => '');
                throw new Error(`HTTP ${response.status}: ${text || response.statusText}`);
            }

            await consumeSSEStream(response);
        }

        // Select request mode: CloudFront (streaming via Lambda) or direct AgentCore (streaming)
        // CloudFront path uses Cognito ID token; AgentCore path uses access token
        const useCloudFront = !!API_URL;
        const doRequest = useCloudFront ? doCloudFrontRequest : doAgentCoreRequest;
        const getToken = useCloudFront && getCognitoIdToken ? getCognitoIdToken : getIdToken;

        try {
            let token = await getToken();
            try {
                await doRequest(token);
            } catch (err) {
                if (err.message?.startsWith('HTTP 401')) {
                    token = await getToken();
                    await doRequest(token);
                } else {
                    throw err;
                }
            }
            onMessageRef.current?.({ type: 'stream_end' });
            setStatus('ready');
        } catch (err) {
            if (err.name === 'AbortError') {
                setStatus('ready');
                return false;
            }
            console.error('Request failed:', err);
            onMessageRef.current?.({ type: 'error', message: err.message || 'Request failed' });
            setStatus('error');
        } finally {
            abortRef.current = null;
        }

        return true;
    }, [status, getIdToken]);

    const abort = useCallback(() => {
        abortRef.current?.abort();
        // Reset session ID so the next request gets clean memory
        // (the aborted request may have saved partial context server-side)
        const newId = generateUUID();
        conversationIdRef.current = newId;
        sessionStorage.setItem('chat_conversation_id', newId);
    }, []);

    const newConversation = useCallback(() => {
        const newId = generateUUID();
        conversationIdRef.current = newId;
        sessionStorage.setItem('chat_conversation_id', newId);
    }, []);

    // Clean up on unmount
    useEffect(() => {
        return () => abortRef.current?.abort();
    }, []);

    const resetStatus = useCallback(() => setStatus('ready'), []);

    return { status, send, abort, newConversation, resetStatus };
}
