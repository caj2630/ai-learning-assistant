import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { AuthShell } from '../components/AuthShell'
import { Button, ErrorText, Field, Input } from '../components/ui'

export function ForgotPage() {
  const [email, setEmail] = useState('')
  const [done, setDone] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await api('/api/auth/password/forgot', {
        method: 'POST',
        body: JSON.stringify({ email }),
      })
      setDone(true)
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell
      title="找回密码"
      footer={
        <p className="mt-4 text-sm">
          <Link className="text-indigo-600" to="/login">
            返回登录
          </Link>
        </p>
      }
    >
      {done ? (
        <p className="text-sm text-slate-600">如果该邮箱已注册，将收到一封重置密码的邮件。</p>
      ) : (
        <form className="space-y-3" onSubmit={onSubmit}>
          <Field label="注册邮箱">
            <Input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </Field>
          <ErrorText error={error} />
          <Button type="submit" disabled={busy} className="w-full">
            {busy ? '提交中…' : '发送重置邮件'}
          </Button>
        </form>
      )}
    </AuthShell>
  )
}
