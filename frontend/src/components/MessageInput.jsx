import { useState, useRef, useEffect } from 'react';

export default function MessageInput({ onSend, onStop, isStreaming, placeholder = 'Ask about recipes...' }) {
    const [text, setText] = useState('');
    const inputRef = useRef(null);
    const historyRef = useRef([]);
    const historyIndexRef = useRef(-1);
    const savedInputRef = useRef('');

    useEffect(() => {
        if (!isStreaming && inputRef.current) {
            inputRef.current.focus();
        }
    }, [isStreaming]);

    const handleSubmit = (e) => {
        e.preventDefault();
        const trimmed = text.trim();
        if (!trimmed) return;
        historyRef.current.push(trimmed);
        historyIndexRef.current = -1;
        onSend(trimmed);
        setText('');
        inputRef.current?.focus();
    };

    const handleKeyDown = (e) => {
        const history = historyRef.current;
        if (history.length === 0) return;

        if (e.key === 'ArrowUp') {
            e.preventDefault();
            if (historyIndexRef.current === -1) {
                savedInputRef.current = text;
                historyIndexRef.current = history.length - 1;
            } else if (historyIndexRef.current > 0) {
                historyIndexRef.current--;
            }
            setText(history[historyIndexRef.current]);
        } else if (e.key === 'ArrowDown') {
            e.preventDefault();
            if (historyIndexRef.current === -1) return;
            if (historyIndexRef.current < history.length - 1) {
                historyIndexRef.current++;
                setText(history[historyIndexRef.current]);
            } else {
                historyIndexRef.current = -1;
                setText(savedInputRef.current);
            }
        } else if (e.key === 'Escape') {
            if (historyIndexRef.current !== -1) {
                e.preventDefault();
                historyIndexRef.current = -1;
                setText(savedInputRef.current);
            }
        }
    };

    return (
        <div className="input-container">
            <form id="message-form" onSubmit={handleSubmit}>
                <input
                    ref={inputRef}
                    type="text"
                    id="message-input"
                    placeholder={placeholder}
                    autoComplete="off"
                    value={text}
                    onChange={(e) => setText(e.target.value)}
                    onKeyDown={handleKeyDown}
                    disabled={isStreaming}
                />
                {isStreaming ? (
                    <button type="button" id="stop-btn" title="Stop" onClick={onStop}>
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
                            <rect x="6" y="6" width="12" height="12" rx="2"></rect>
                        </svg>
                    </button>
                ) : (
                    <button type="submit" id="send-btn" title="Send">
                        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <line x1="22" y1="2" x2="11" y2="13"></line>
                            <polygon points="22 2 15 22 11 13 2 9 22 2"></polygon>
                        </svg>
                    </button>
                )}
            </form>
        </div>
    );
}
