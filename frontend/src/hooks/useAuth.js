import { useState, useCallback, useEffect } from 'react';
import {
    CognitoUserPool,
    CognitoUser,
    CognitoUserAttribute,
    AuthenticationDetails,
} from 'amazon-cognito-identity-js';

const userPool = new CognitoUserPool({
    UserPoolId: import.meta.env.VITE_COGNITO_USER_POOL_ID,
    ClientId: import.meta.env.VITE_COGNITO_CLIENT_ID,
});

export default function useAuth() {
    const [isAuthenticated, setIsAuthenticated] = useState(false);
    const [userEmail, setUserEmail] = useState('');
    const [loading, setLoading] = useState(true);

    // Check for existing session on mount
    useEffect(() => {
        const currentUser = userPool.getCurrentUser();
        if (!currentUser) {
            setLoading(false);
            return;
        }

        currentUser.getSession((err, session) => {
            if (!err && session && session.isValid()) {
                setIsAuthenticated(true);
                currentUser.getUserAttributes((attrErr, attributes) => {
                    if (!attrErr && attributes) {
                        const email = attributes.find((a) => a.Name === 'email');
                        if (email) setUserEmail(email.Value);
                    }
                    setLoading(false);
                });
            } else {
                setLoading(false);
            }
        });
    }, []);

    const signUp = useCallback((email, password) => {
        return new Promise((resolve, reject) => {
            const attributeList = [
                new CognitoUserAttribute({ Name: 'email', Value: email }),
            ];
            userPool.signUp(email, password, attributeList, null, (err, result) => {
                if (err) return reject(err);
                resolve(result);
            });
        });
    }, []);

    const confirmSignUp = useCallback((email, code) => {
        return new Promise((resolve, reject) => {
            const cognitoUser = new CognitoUser({ Username: email, Pool: userPool });
            cognitoUser.confirmRegistration(code, true, (err, result) => {
                if (err) return reject(err);
                resolve(result);
            });
        });
    }, []);

    const [pendingUser, setPendingUser] = useState(null);

    const signIn = useCallback((email, password) => {
        return new Promise((resolve, reject) => {
            const authDetails = new AuthenticationDetails({
                Username: email,
                Password: password,
            });
            const cognitoUser = new CognitoUser({ Username: email, Pool: userPool });

            cognitoUser.authenticateUser(authDetails, {
                onSuccess: (session) => {
                    setIsAuthenticated(true);
                    cognitoUser.getUserAttributes((err, attributes) => {
                        if (!err && attributes) {
                            const emailAttr = attributes.find((a) => a.Name === 'email');
                            if (emailAttr) setUserEmail(emailAttr.Value);
                        }
                    });
                    resolve(session);
                },
                onFailure: (err) => reject(err),
                newPasswordRequired: () => {
                    setPendingUser(cognitoUser);
                    const err = new Error('New password required');
                    err.code = 'NewPasswordRequired';
                    reject(err);
                },
            });
        });
    }, []);

    const completeNewPassword = useCallback((newPassword) => {
        return new Promise((resolve, reject) => {
            if (!pendingUser) return reject(new Error('No pending password challenge'));
            pendingUser.completeNewPasswordChallenge(newPassword, {}, {
                onSuccess: (session) => {
                    setPendingUser(null);
                    setIsAuthenticated(true);
                    pendingUser.getUserAttributes((err, attributes) => {
                        if (!err && attributes) {
                            const emailAttr = attributes.find((a) => a.Name === 'email');
                            if (emailAttr) setUserEmail(emailAttr.Value);
                        }
                    });
                    resolve(session);
                },
                onFailure: (err) => reject(err),
            });
        });
    }, [pendingUser]);

    const signOut = useCallback(() => {
        const currentUser = userPool.getCurrentUser();
        if (currentUser) currentUser.signOut();
        setIsAuthenticated(false);
        setUserEmail('');
    }, []);

    // Access token for AgentCore (has client_id claim)
    const getIdToken = useCallback(() => {
        return new Promise((resolve, reject) => {
            const currentUser = userPool.getCurrentUser();
            if (!currentUser) return reject(new Error('Not signed in'));

            currentUser.getSession((err, session) => {
                if (err) return reject(err);
                if (!session.isValid()) return reject(new Error('Session expired'));
                resolve(session.getAccessToken().getJwtToken());
            });
        });
    }, []);

    // ID token for Cognito Identity Pool federation (has aud claim)
    const getCognitoIdToken = useCallback(() => {
        return new Promise((resolve, reject) => {
            const currentUser = userPool.getCurrentUser();
            if (!currentUser) return reject(new Error('Not signed in'));

            currentUser.getSession((err, session) => {
                if (err) return reject(err);
                if (!session.isValid()) return reject(new Error('Session expired'));
                resolve(session.getIdToken().getJwtToken());
            });
        });
    }, []);

    return {
        isAuthenticated,
        userEmail,
        loading,
        signUp,
        confirmSignUp,
        signIn,
        completeNewPassword,
        pendingUser,
        signOut,
        getIdToken,
        getCognitoIdToken,
    };
}
