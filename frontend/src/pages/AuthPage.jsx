import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import Logo from '../components/Logo'

// JAGP Paddock (paddock.jagp.live): signs the person in there, then sends them back with a ticket (#paddock=…)
const PADDOCK_URL = (import.meta.env.VITE_PADDOCK_URL || 'https://paddock.jagp.live').replace(/\/+$/, '')

// Login, sign-up and password reset. mode = "login" | "signup" | "forgot".
// Sign-up: invite code + email -> 6-digit code from the email -> username + password.
// Forgot:  email -> code from the email + new password.
const TITLES = {
  login: 'Welcome back',
  'signup:start': 'Join JAGP',
  'signup:verify': 'Check your email',
  'signup:account': 'Create your account',
  'forgot:start': 'Reset password',
  'forgot:verify': 'Choose a new password',
}

export default function AuthPage({ mode }) {
  const { login, authWith } = useAuth()
  const navigate = useNavigate()

  const [step, setStep] = useState('start') // start | verify | account
  const [inviteCode, setInviteCode] = useState('')
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')
  const [signupToken, setSignupToken] = useState('')
  const [username, setUsername] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)

  const key = mode === 'login' ? 'login' : `${mode}:${step}`
  const post = (path, body) => api(path, { method: 'POST', body })

  async function sendCode() {
    if (mode === 'signup') await post('/auth/signup/start', { invite_code: inviteCode, email })
    else await post('/auth/password/forgot', { email })
    setNotice(`We sent a 6-digit code to ${email}.`)
  }

  async function run(action) {
    setError('')
    setBusy(true)
    try {
      await action()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  function handleSubmit(e) {
    e.preventDefault()
    run(async () => {
      if (key === 'login') {
        await login(email, password)
        navigate('/', { replace: true })
      } else if (step === 'start') {
        await sendCode()
        setStep('verify')
      } else if (key === 'signup:verify') {
        const res = await post('/auth/signup/verify', { invite_code: inviteCode, email, code })
        setSignupToken(res.signup_token)
        setNotice('')
        setStep('account')
      } else if (key === 'signup:account') {
        await authWith('/auth/signup', {
          signup_token: signupToken,
          username,
          display_name: displayName,
          password,
        })
        navigate('/', { replace: true })
      } else if (key === 'forgot:verify') {
        await authWith('/auth/password/reset', { email, code, password })
        navigate('/', { replace: true })
      }
    })
  }

  const showEmail = key === 'login' || step === 'start'
  const showPassword = key === 'login' || key === 'signup:account' || key === 'forgot:verify'
  const newPassword = mode !== 'login'
  const submitLabel = {
    login: 'Log in',
    'signup:start': 'Send code',
    'signup:verify': 'Verify',
    'signup:account': 'Create account',
    'forgot:start': 'Send code',
    'forgot:verify': 'Save and log in',
  }[key]

  return (
    <div className="auth-screen">
      <form className="auth-card" onSubmit={handleSubmit}>
        <Logo big />
        <h1>{TITLES[key]}</h1>

        {key === 'signup:start' && (
          <label>
            Invite code
            <input
              autoComplete="off"
              autoCapitalize="characters"
              value={inviteCode}
              onChange={(e) => setInviteCode(e.target.value.toUpperCase())}
              placeholder="ABCD-EFGH"
              required
            />
            <small>Your team leader or the organizers gave you this code.</small>
          </label>
        )}

        {showEmail && (
          <label>
            Email
            <input
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </label>
        )}

        {step === 'verify' && mode !== 'login' && (
          <>
            {notice && <p className="auth-notice">{notice}</p>}
            <label>
              Code from the email
              <input
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="[0-9]{6}"
                maxLength={6}
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
                required
              />
              <small>
                No email? Check spam, or{' '}
                <button type="button" className="link-btn" onClick={() => run(sendCode)}>
                  send a new code
                </button>
                .
              </small>
            </label>
          </>
        )}

        {key === 'signup:account' && (
          <>
            <label>
              Name
              <input
                autoComplete="name"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                maxLength={50}
              />
              <small>Shown in chats, e.g. your full name.</small>
            </label>
            <label>
              Username
              <input
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value.toLowerCase())}
                minLength={3}
                maxLength={30}
                pattern="[a-z0-9_]+"
                title="Lowercase letters, numbers and _"
                required
              />
              <small>Lowercase letters, numbers and _ — people find you by this.</small>
            </label>
          </>
        )}

        {showPassword && (
          <label>
            {key === 'forgot:verify' ? 'New password' : 'Password'}
            <input
              type="password"
              autoComplete={newPassword ? 'new-password' : 'current-password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              minLength={newPassword ? 8 : undefined}
              required
            />
            {newPassword && <small>At least 8 characters.</small>}
          </label>
        )}

        {error && (
          <p className="auth-error" role="alert">
            {error}
          </p>
        )}

        <button className="primary-btn" type="submit" disabled={busy}>
          {busy ? 'Please wait…' : submitLabel}
        </button>

        {mode === 'login' && (
          <>
            <div className="auth-or">or</div>
            <a className="paddock-btn" href={`${PADDOCK_URL}/#to=diwan`}>
              Sign in with JAGP Paddock
            </a>
            <small className="muted paddock-hint">
              Use your Paddock username and password. You come back here signed in.
            </small>
          </>
        )}

        <p className="auth-switch">
          {mode === 'login' ? (
            <>
              <Link to="/forgot">Forgot password?</Link>
              <br />
              Have an invite code? <Link to="/signup">Create an account</Link>
            </>
          ) : (
            <>
              Already have an account? <Link to="/login">Log in</Link>
            </>
          )}
        </p>
      </form>
    </div>
  )
}
