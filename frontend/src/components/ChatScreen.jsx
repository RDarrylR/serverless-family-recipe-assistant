import { useState, useCallback, useRef } from 'react';
import { useAuthContext } from '../contexts/AuthContext';
import useChat from '../hooks/useChat';
import useTextToSpeech from '../hooks/useTextToSpeech';
import MessageList from './MessageList';
import MessageInput from './MessageInput';

let nextId = 1;

export default function ChatScreen() {
    const { userEmail, signOut, getIdToken, getCognitoIdToken } = useAuthContext();
    const [messages, setMessages] = useState([]);
    const [isTyping, setIsTyping] = useState(false);
    const [activeTool, setActiveTool] = useState(null);
    const lastUserMessageRef = useRef(null);
    const tts = useTextToSpeech({ getIdToken: getCognitoIdToken });

    const handleMessage = useCallback((data) => {
        if (data.type === 'typing') {
            setIsTyping(true);
            setActiveTool(null);
        } else if (data.type === 'tool_use') {
            setActiveTool(data.tool_name);
            setIsTyping(true);
        } else if (data.type === 'chunk') {
            setIsTyping(false);
            setActiveTool(null);
            setMessages((prev) => {
                const last = prev[prev.length - 1];
                if (last?.sender === 'bot' && last.streaming) {
                    return [...prev.slice(0, -1), { ...last, text: last.text + data.content }];
                }
                return [...prev, { id: nextId++, text: data.content, sender: 'bot', streaming: true }];
            });
        } else if (data.type === 'stream_end') {
            setMessages((prev) => {
                const last = prev[prev.length - 1];
                if (last?.sender === 'bot' && last.streaming) {
                    return [...prev.slice(0, -1), { ...last, streaming: false }];
                }
                return prev;
            });
        } else if (data.type === 'error') {
            setIsTyping(false);
            setActiveTool(null);
            const savedMessage = lastUserMessageRef.current;
            setMessages((prev) => [...prev, {
                id: nextId++,
                text: data.message,
                sender: 'bot',
                isError: true,
                retry: savedMessage ? () => handleSend(savedMessage) : null,
            }]);
        }
    }, []);

    const { status, send, abort, newConversation, resetStatus } = useChat({ getIdToken, getCognitoIdToken, onMessage: handleMessage });

    const handleStop = () => {
        abort();
        setIsTyping(false);
        setActiveTool(null);
        setMessages((prev) => {
            const last = prev[prev.length - 1];
            if (last?.sender === 'bot' && last.streaming) {
                return [...prev.slice(0, -1), { ...last, streaming: false }];
            }
            return prev;
        });
    };

    const handleSend = (text) => {
        lastUserMessageRef.current = text;
        setMessages((prev) => [...prev, { id: nextId++, text, sender: 'user' }]);
        send(text);
    };

    const placeholder =
        status === 'ready' ? 'Ask about recipes...' :
        status === 'streaming' ? 'Waiting for response...' :
        'An error occurred. Try again.';

    return (
        <div id="chat-screen" className="screen">
            <header>
                <h1>Family Recipe Assistant</h1>
                <div className="header-actions">
                    <button
                        className="btn-secondary"
                        onClick={() => { if (status === 'streaming') abort(); setMessages([]); setIsTyping(false); setActiveTool(null); tts.stop(); newConversation(); resetStatus(); }}
                        title="Start a new conversation"
                    >
                        New Chat
                    </button>
                    <span id="user-email">{userEmail}</span>
                    <button
                        className={`btn-secondary cooking-mode-btn${tts.cookingMode ? ' active' : ''}`}
                        onClick={() => { tts.setCookingMode(!tts.cookingMode); if (tts.cookingMode) tts.stop(); }}
                        title={tts.cookingMode ? 'Disable cooking mode' : 'Enable cooking mode (auto-read responses)'}
                    >
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                            <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon>
                            {tts.cookingMode ? (
                                <>
                                    <path d="M15.54 8.46a5 5 0 0 1 0 7.07"></path>
                                    <path d="M19.07 4.93a10 10 0 0 1 0 14.14"></path>
                                </>
                            ) : (
                                <line x1="23" y1="9" x2="17" y2="15"></line>
                            )}
                        </svg>
                        {tts.cookingMode ? ' Cooking Mode' : ''}
                    </button>
                    <button id="signout-btn" className="btn-secondary" onClick={signOut}>
                        Sign Out
                    </button>
                </div>
            </header>

            <MessageList messages={messages} isTyping={isTyping} activeTool={activeTool} tts={tts} />

            <MessageInput
                onSend={handleSend}
                onStop={handleStop}
                isStreaming={status === 'streaming'}
                placeholder={placeholder}
            />
        </div>
    );
}
