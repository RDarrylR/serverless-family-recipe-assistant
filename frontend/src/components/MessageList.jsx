import { useEffect, useRef } from 'react';
import { marked } from 'marked';
import TypingIndicator from './TypingIndicator';

export default function MessageList({ messages, isTyping, activeTool, tts }) {
    const containerRef = useRef(null);

    useEffect(() => {
        if (containerRef.current) {
            containerRef.current.scrollTop = containerRef.current.scrollHeight;
        }
    }, [messages, isTyping]);

    // Auto-speak new bot messages in cooking mode
    const lastSpokenRef = useRef(null);
    useEffect(() => {
        if (!tts?.cookingMode) return;
        const last = messages[messages.length - 1];
        if (last?.sender === 'bot' && !last.streaming && last.id !== lastSpokenRef.current) {
            lastSpokenRef.current = last.id;
            tts.speak(last.text, last.id);
        }
    }, [messages, tts]);

    return (
        <div id="messages" className="messages-container" ref={containerRef}>
            {/* Welcome message */}
            <div className="message bot">
                <div className="message-content">
                    <p>Welcome! I can help you find recipes, plan meals, and track macros.</p>
                    <p>Try asking:</p>
                    <ul>
                        <li>"What bread recipes do you have?"</li>
                        <li>"Show me recipes under 5g net carbs"</li>
                        <li>"Find desserts with almond flour"</li>
                    </ul>
                </div>
            </div>

            {messages.map((msg) => (
                <div key={msg.id} className={`message ${msg.sender}${msg.isError ? ' error' : ''}`}>
                    {msg.sender === 'bot' ? (
                        <>
                            <div
                                className={`message-content${msg.streaming ? ' streaming' : ''}`}
                                dangerouslySetInnerHTML={{
                                    __html: marked.parse(msg.text) + (msg.streaming ? '<span class="cursor">▍</span>' : '')
                                }}
                            />
                            {msg.isError && msg.retry && (
                                <button className="retry-btn" onClick={msg.retry}>Retry</button>
                            )}
                            {!msg.streaming && tts && (() => {
                                const isThis = tts.speakingId === msg.id;
                                const isPaused = isThis && tts.paused;
                                const isPlaying = isThis && tts.speaking && !tts.paused;
                                const title = isPlaying ? 'Pause' : isPaused ? 'Resume' : 'Read aloud';
                                return (
                                    <div className="tts-controls">
                                        <button
                                            className={`tts-btn${isThis ? ' active' : ''}`}
                                            onClick={() => tts.speak(msg.text, msg.id)}
                                            title={title}
                                            aria-label={title}
                                        >
                                            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                                                {isPlaying ? (
                                                    <>
                                                        <rect x="6" y="4" width="4" height="16"></rect>
                                                        <rect x="14" y="4" width="4" height="16"></rect>
                                                    </>
                                                ) : isPaused ? (
                                                    <polygon points="5 3 19 12 5 21 5 3"></polygon>
                                                ) : (
                                                    <>
                                                        <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon>
                                                        <path d="M15.54 8.46a5 5 0 0 1 0 7.07"></path>
                                                        <path d="M19.07 4.93a10 10 0 0 1 0 14.14"></path>
                                                    </>
                                                )}
                                            </svg>
                                        </button>
                                        {isThis && (
                                            <button
                                                className="tts-btn active"
                                                onClick={() => tts.restart()}
                                                title="Restart from beginning"
                                                aria-label="Restart from beginning"
                                            >
                                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                                                    <polygon points="1 4 1 20 1 4"></polygon>
                                                    <line x1="1" y1="4" x2="1" y2="20"></line>
                                                    <polygon points="7 4 21 12 7 20 7 4"></polygon>
                                                </svg>
                                            </button>
                                        )}
                                    </div>
                                );
                            })()}
                        </>
                    ) : (
                        <div className="message-content">{msg.text}</div>
                    )}
                </div>
            ))}

            {isTyping && <TypingIndicator activeTool={activeTool} />}
        </div>
    );
}
