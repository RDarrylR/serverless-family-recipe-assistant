import { useState, useCallback, useEffect, useRef } from 'react';
import { PollyClient, SynthesizeSpeechCommand } from '@aws-sdk/client-polly';
import { fromCognitoIdentityPool } from '@aws-sdk/credential-providers';

const REGION = import.meta.env.VITE_AWS_REGION || 'us-east-1';
const IDENTITY_POOL_ID = import.meta.env.VITE_COGNITO_IDENTITY_POOL_ID;
const USER_POOL_ID = import.meta.env.VITE_COGNITO_USER_POOL_ID;

function stripMarkdown(text) {
    return text
        .replace(/```[\s\S]*?```/g, '')
        .replace(/`[^`]+`/g, '')
        .replace(/!\[.*?\]\(.*?\)/g, '')
        .replace(/\[([^\]]+)\]\(.*?\)/g, '$1')
        .replace(/#{1,6}\s+/g, '')
        .replace(/(\*\*|__)(.*?)\1/g, '$2')
        .replace(/(\*|_)(.*?)\1/g, '$2')
        .replace(/~~(.*?)~~/g, '$1')
        .replace(/^\s*[-*+]\s+/gm, '')
        .replace(/^\s*\d+\.\s+/gm, '')
        .replace(/^\s*>\s+/gm, '')
        .replace(/\|/g, ', ')
        .replace(/-{3,}/g, '')
        .replace(/\n{2,}/g, '. ')
        .replace(/\n/g, '. ')
        .replace(/\s{2,}/g, ' ')
        .trim();
}

// First chunk is smaller for faster time-to-audio, rest can be larger.
const FIRST_CHUNK_MAX = 400;
const POLLY_MAX = 2900;

function chunkText(text) {
    if (text.length <= FIRST_CHUNK_MAX) return [text];

    const chunks = [];
    let remaining = text;
    let isFirst = true;

    while (remaining.length > 0) {
        const maxLen = isFirst ? FIRST_CHUNK_MAX : POLLY_MAX;
        isFirst = false;

        if (remaining.length <= maxLen) {
            chunks.push(remaining);
            break;
        }
        let cut = -1;
        for (const sep of ['. ', '! ', '? ', '; ', ', ']) {
            const idx = remaining.lastIndexOf(sep, maxLen);
            if (idx > cut) cut = idx + sep.length;
        }
        if (cut <= 0) cut = remaining.lastIndexOf(' ', maxLen);
        if (cut <= 0) cut = maxLen;
        chunks.push(remaining.slice(0, cut).trim());
        remaining = remaining.slice(cut).trim();
    }
    return chunks.filter(Boolean);
}

async function fetchPollyAudio(client, text) {
    const command = new SynthesizeSpeechCommand({
        Text: text,
        OutputFormat: 'mp3',
        VoiceId: 'Ruth',
        Engine: 'generative',
    });
    const response = await client.send(command);
    const blob = new Blob(
        [await response.AudioStream.transformToByteArray()],
        { type: 'audio/mpeg' }
    );
    return URL.createObjectURL(blob);
}

export default function useTextToSpeech({ getIdToken } = {}) {
    const [speaking, setSpeaking] = useState(false);
    const [paused, setPaused] = useState(false);
    const [speakingId, setSpeakingId] = useState(null);
    const [cookingMode, setCookingMode] = useState(false);
    const cancelledRef = useRef(false);
    const audioRef = useRef(null);
    const pollyClientRef = useRef(null);
    const pauseResolveRef = useRef(null);
    const warmRef = useRef(false);

    const currentTextRef = useRef(null);
    const currentMsgIdRef = useRef(null);

    const pollyAvailable = !!(IDENTITY_POOL_ID && USER_POOL_ID && getIdToken);

    function getPollyClient(idToken) {
        if (pollyClientRef.current) return pollyClientRef.current;

        const providerName = `cognito-idp.${REGION}.amazonaws.com/${USER_POOL_ID}`;
        pollyClientRef.current = new PollyClient({
            region: REGION,
            credentials: fromCognitoIdentityPool({
                clientConfig: { region: REGION },
                identityPoolId: IDENTITY_POOL_ID,
                logins: { [providerName]: idToken },
            }),
        });
        return pollyClientRef.current;
    }

    const refreshPollyClient = useCallback((idToken) => {
        pollyClientRef.current = null;
        return getPollyClient(idToken);
    }, []);

    // Pre-warm: create the Polly client and resolve credentials on mount
    // so the first TTS click doesn't pay the credential exchange penalty.
    useEffect(() => {
        if (!pollyAvailable || warmRef.current) return;
        warmRef.current = true;
        (async () => {
            try {
                const idToken = await getIdToken();
                const client = refreshPollyClient(idToken);
                // Force credential resolution by making a tiny synthesis call
                await client.send(new SynthesizeSpeechCommand({
                    Text: '.', OutputFormat: 'mp3', VoiceId: 'Ruth', Engine: 'neural',
                }));
            } catch {
                // Warm-up failure is non-fatal
            }
        })();
    }, [pollyAvailable, getIdToken, refreshPollyClient]);

    const stop = useCallback(() => {
        cancelledRef.current = true;
        if (audioRef.current) {
            audioRef.current.pause();
            audioRef.current = null;
        }
        if (pauseResolveRef.current) {
            pauseResolveRef.current();
            pauseResolveRef.current = null;
        }
        window.speechSynthesis?.cancel();
        setSpeaking(false);
        setPaused(false);
        setSpeakingId(null);
    }, []);

    const pause = useCallback(() => {
        if (audioRef.current && !audioRef.current.paused) {
            audioRef.current.pause();
            setPaused(true);
        } else if (window.speechSynthesis?.speaking) {
            window.speechSynthesis.pause();
            setPaused(true);
        }
    }, []);

    const resume = useCallback(() => {
        if (audioRef.current?.paused) {
            audioRef.current.play();
            setPaused(false);
        } else if (window.speechSynthesis?.paused) {
            window.speechSynthesis.resume();
            setPaused(false);
        }
    }, []);

    const speakWithPolly = useCallback(async (text, messageId) => {
        cancelledRef.current = false;
        currentTextRef.current = text;
        currentMsgIdRef.current = messageId;
        const clean = stripMarkdown(text);
        if (!clean) return;

        setSpeaking(true);
        setPaused(false);
        setSpeakingId(messageId);

        try {
            const idToken = await getIdToken();
            const client = refreshPollyClient(idToken);
            const chunks = chunkText(clean);

            // Pre-fetch first chunk immediately
            let nextAudioPromise = cancelledRef.current ? null : fetchPollyAudio(client, chunks[0]);

            for (let i = 0; i < chunks.length; i++) {
                if (cancelledRef.current) break;

                // Await the pre-fetched audio for this chunk
                const url = await nextAudioPromise;
                if (cancelledRef.current) { URL.revokeObjectURL(url); break; }

                // Start pre-fetching next chunk while this one plays
                if (i + 1 < chunks.length && !cancelledRef.current) {
                    nextAudioPromise = fetchPollyAudio(client, chunks[i + 1]);
                }

                await new Promise((resolve) => {
                    const audio = new Audio(url);
                    audioRef.current = audio;
                    audio.onended = () => { URL.revokeObjectURL(url); resolve(); };
                    audio.onerror = () => { URL.revokeObjectURL(url); resolve(); };
                    if (cancelledRef.current) { URL.revokeObjectURL(url); resolve(); return; }
                    pauseResolveRef.current = resolve;
                    audio.play();
                });
                pauseResolveRef.current = null;
            }
        } catch (err) {
            if (!cancelledRef.current) {
                console.error('Polly TTS failed:', err);
            }
        } finally {
            if (!cancelledRef.current) {
                setSpeaking(false);
                setPaused(false);
                setSpeakingId(null);
            }
            audioRef.current = null;
            pauseResolveRef.current = null;
        }
    }, [getIdToken, refreshPollyClient]);

    const speakWithBrowser = useCallback((text, messageId) => {
        const synth = window.speechSynthesis;
        if (!synth) return;

        cancelledRef.current = false;
        currentTextRef.current = text;
        currentMsgIdRef.current = messageId;
        const clean = stripMarkdown(text);
        if (!clean) return;

        const chunks = chunkText(clean);
        setSpeaking(true);
        setPaused(false);
        setSpeakingId(messageId);

        function speakChunk(index) {
            if (cancelledRef.current || index >= chunks.length) {
                if (!cancelledRef.current) {
                    setSpeaking(false);
                    setPaused(false);
                    setSpeakingId(null);
                }
                return;
            }
            const utterance = new SpeechSynthesisUtterance(chunks[index]);
            utterance.rate = 0.95;
            utterance.onend = () => speakChunk(index + 1);
            utterance.onerror = (e) => {
                if (e.error !== 'interrupted' && e.error !== 'canceled') {
                    setSpeaking(false);
                    setPaused(false);
                    setSpeakingId(null);
                }
            };
            synth.speak(utterance);
        }
        speakChunk(0);
    }, []);

    const restart = useCallback(() => {
        const text = currentTextRef.current;
        const msgId = currentMsgIdRef.current;
        if (!text || !msgId) return;

        stop();

        setTimeout(() => {
            if (pollyAvailable) {
                speakWithPolly(text, msgId);
            } else {
                speakWithBrowser(text, msgId);
            }
        }, 50);
    }, [stop, pollyAvailable, speakWithPolly, speakWithBrowser]);

    // Toggle: play new message / pause / resume
    const speak = useCallback((text, messageId) => {
        // Same message: toggle pause/resume
        if (speakingId === messageId && speaking) {
            if (paused) {
                resume();
            } else {
                pause();
            }
            return;
        }

        // Different message or not speaking: stop current and start new
        stop();

        if (pollyAvailable) {
            speakWithPolly(text, messageId);
        } else {
            speakWithBrowser(text, messageId);
        }
    }, [speakingId, speaking, paused, stop, pause, resume, pollyAvailable, speakWithPolly, speakWithBrowser]);

    useEffect(() => {
        return () => {
            window.speechSynthesis?.cancel();
            if (audioRef.current) {
                audioRef.current.pause();
                audioRef.current = null;
            }
        };
    }, []);

    return { speak, stop, restart, speaking, paused, speakingId, cookingMode, setCookingMode };
}
