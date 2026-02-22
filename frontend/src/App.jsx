import { useAuthContext } from './contexts/AuthContext';
import AuthScreen from './components/AuthScreen';
import ChatScreen from './components/ChatScreen';

export default function App() {
    const { isAuthenticated, loading } = useAuthContext();

    if (loading) return (
        <div id="auth-screen" className="screen">
            <div className="auth-container loading-skeleton">
                <h1>Family Recipe Assistant</h1>
                <p className="subtitle">Loading...</p>
            </div>
        </div>
    );

    return isAuthenticated ? <ChatScreen /> : <AuthScreen />;
}
