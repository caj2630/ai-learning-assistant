import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { AuthShell } from '../components/AuthShell'
import { Button, ErrorText, Field, Input } from '../components/ui'

export function ResetPage() {
  const [params] = useSearchParams()
  const token = params.get('token') ?? ''
  const navigate = useNavigate()
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    if (password !== confirm) {
      setError(new Error('两次输入的密码不一致'))
      return
    }
    setBusy(true)
    try {
      await api('/api/auth/password/reset', {
        method: 'POST',
        body: JSON.stringify({ token, new_password: password }),
      })
      navigate('/login')
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell
      title="重置密码"
      footer={
        <p className="mt-4 text-sm">
          <Link className="text-indigo-600" to="/login">
            返回登录
          </Link>
        </p>
      }
    >
      {token ? (
        <form className="space-y-3" onSubmit={onSubmit}>
          <Field label="新密码（至少 8 位，含字母和数字）">
            <Input
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          <Field label="确认新密码">
            <Input
              type="password"
              required
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
            />
          </Field>
          <ErrorText error={error} />
          <Button type="submit" disabled={busy} className="w-full">
            {busy ? '提交中…' : '重置密码'}
          </Button>
        </form>
      ) : (
        <p className="text-sm text-red-600">重置链接缺少令牌，请重新发起找回密码。</p>
      )}
    </AuthShell>
  )
}
