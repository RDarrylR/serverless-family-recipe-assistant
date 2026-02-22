import { useState } from 'react';
import { useAuthContext } from '../contexts/AuthContext';

const ALLOW_SIGNUP = import.meta.env.VITE_ALLOW_SIGNUP === 'true';

export default function AuthScreen() {
    const { signIn, signUp, confirmSignUp, completeNewPassword, pendingUser } = useAuthContext();

    const [activeTab, setActiveTab] = useState('signin');
    const [error, setError] = useState('');

    // Sign-in form state
    const [signinEmail, setSigninEmail] = useState('');
    const [signinPassword, setSigninPassword] = useState('');

    // New password form state (admin-created users)
    const [newPassword, setNewPassword] = useState('');
    const [newPasswordConfirm, setNewPasswordConfirm] = useState('');

    // Sign-up form state
    const [signupEmail, setSignupEmail] = useState('');
    const [signupPassword, setSignupPassword] = useState('');
    const [signupConfirm, setSignupConfirm] = useState('');

    // Verify form state
    const [showVerify, setShowVerify] = useState(false);
    const [pendingEmail, setPendingEmail] = useState('');
    const [verifyCode, setVerifyCode] = useState('');

    const handleTabChange = (tab) => {
        setActiveTab(tab);
        setShowVerify(false);
        setError('');
    };

    const handleSignIn = async (e) => {
        e.preventDefault();
        setError('');
        try {
            await signIn(signinEmail, signinPassword);
        } catch (err) {
            if (err.code === 'NewPasswordRequired') {
                setError('');
                return; // UI switches to new password form via pendingUser state
            }
            setError(err.message || 'Sign in failed');
        }
    };

    const handleNewPassword = async (e) => {
        e.preventDefault();
        setError('');
        if (newPassword !== newPasswordConfirm) {
            setError('Passwords do not match');
            return;
        }
        try {
            await completeNewPassword(newPassword);
        } catch (err) {
            setError(err.message || 'Password change failed');
        }
    };

    const handleSignUp = async (e) => {
        e.preventDefault();
        setError('');
        if (signupPassword !== signupConfirm) {
            setError('Passwords do not match');
            return;
        }
        try {
            await signUp(signupEmail, signupPassword);
            setPendingEmail(signupEmail);
            setShowVerify(true);
        } catch (err) {
            setError(err.message || 'Sign up failed');
        }
    };

    const handleVerify = async (e) => {
        e.preventDefault();
        setError('');
        try {
            await confirmSignUp(pendingEmail, verifyCode);
            setShowVerify(false);
            setActiveTab('signin');
            alert('Email verified! Please sign in.');
        } catch (err) {
            setError(err.message || 'Verification failed');
        }
    };

    return (
        <div id="auth-screen" className="screen">
            <div className="auth-container">
                <h1>Family Recipe Assistant</h1>
                <p className="subtitle">Search your recipes, plan meals, track macros</p>

                {ALLOW_SIGNUP && (
                    <div id="auth-tabs">
                        <button
                            className={`tab ${activeTab === 'signin' ? 'active' : ''}`}
                            onClick={() => handleTabChange('signin')}
                        >
                            Sign In
                        </button>
                        <button
                            className={`tab ${activeTab === 'signup' ? 'active' : ''}`}
                            onClick={() => handleTabChange('signup')}
                        >
                            Sign Up
                        </button>
                    </div>
                )}

                {pendingUser && (
                    <form id="new-password-form" className="auth-form" onSubmit={handleNewPassword}>
                        <p>Please set a new password to continue.</p>
                        <input
                            type="password"
                            placeholder="New Password (min 8 chars)"
                            required
                            minLength={8}
                            value={newPassword}
                            onChange={(e) => setNewPassword(e.target.value)}
                        />
                        <input
                            type="password"
                            placeholder="Confirm New Password"
                            required
                            minLength={8}
                            value={newPasswordConfirm}
                            onChange={(e) => setNewPasswordConfirm(e.target.value)}
                        />
                        <button type="submit" className="btn-primary">Set Password</button>
                        {error && <p className="error">{error}</p>}
                    </form>
                )}

                {!pendingUser && !showVerify && activeTab === 'signin' && (
                    <form id="signin-form" className="auth-form" onSubmit={handleSignIn}>
                        <input
                            type="email"
                            id="signin-email"
                            placeholder="Email"
                            required
                            value={signinEmail}
                            onChange={(e) => setSigninEmail(e.target.value)}
                        />
                        <input
                            type="password"
                            id="signin-password"
                            placeholder="Password"
                            required
                            value={signinPassword}
                            onChange={(e) => setSigninPassword(e.target.value)}
                        />
                        <button type="submit" className="btn-primary">Sign In</button>
                        {error && <p id="signin-error" className="error">{error}</p>}
                    </form>
                )}

                {ALLOW_SIGNUP && !showVerify && activeTab === 'signup' && (
                    <form id="signup-form" className="auth-form" onSubmit={handleSignUp}>
                        <input
                            type="email"
                            id="signup-email"
                            placeholder="Email"
                            required
                            value={signupEmail}
                            onChange={(e) => setSignupEmail(e.target.value)}
                        />
                        <input
                            type="password"
                            id="signup-password"
                            placeholder="Password (min 8 chars)"
                            required
                            minLength={8}
                            value={signupPassword}
                            onChange={(e) => setSignupPassword(e.target.value)}
                        />
                        <input
                            type="password"
                            id="signup-confirm"
                            placeholder="Confirm Password"
                            required
                            minLength={8}
                            value={signupConfirm}
                            onChange={(e) => setSignupConfirm(e.target.value)}
                        />
                        <button type="submit" className="btn-primary">Sign Up</button>
                        {error && <p id="signup-error" className="error">{error}</p>}
                    </form>
                )}

                {ALLOW_SIGNUP && showVerify && (
                    <form id="verify-form" className="auth-form" onSubmit={handleVerify}>
                        <p>Check your email for a verification code.</p>
                        <input
                            type="text"
                            id="verify-code"
                            placeholder="Verification Code"
                            required
                            value={verifyCode}
                            onChange={(e) => setVerifyCode(e.target.value)}
                        />
                        <button type="submit" className="btn-primary">Verify</button>
                        {error && <p id="verify-error" className="error">{error}</p>}
                    </form>
                )}
            </div>
        </div>
    );
}
