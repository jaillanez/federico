import { useEffect, useState } from 'preact/hooks';
import { ApiError, get, post, put, type MailSecurity, type MailSettings as M } from '../api';
import { Btn, Card, ErrorBox, Spinner } from '../ui';
import { Field, TextField } from '../../forms/fields';
import { controlClass } from '@/components/ui/control';

const SECURITY: { value: MailSecurity; label: string }[] = [
  { value: 'starttls', label: 'STARTTLS (puerto 587, lo más común)' },
  { value: 'ssl', label: 'SSL/TLS (puerto 465)' },
  { value: 'ninguna', label: 'Sin cifrado (no recomendado)' },
];

/** Outgoing mail (SMTP): where lead notifications and client confirmations are sent from. */
export default function MailSettings() {
  const [m, setM] = useState<M | null>(null);
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState<'save' | 'test' | null>(null);

  useEffect(() => {
    get<M>('/admin/settings/mail').then(setM, (e: Error) => setError(e.message));
  }, []);
  if (!m) return error ? <ErrorBox error={error} /> : <Spinner />;

  const set = <K extends keyof M>(k: K, v: M[K]) => {
    setStatus(null);
    setM({ ...m, [k]: v });
  };
  const useGmail = () => {
    const account = m.usuario || m.avisos_a;
    setStatus(null);
    setM({
      ...m,
      host: 'smtp.gmail.com',
      port: 587,
      seguridad: 'starttls',
      usuario: account,
      remitente_email: account,
    });
  };
  const fail = (err: unknown, fallback: string) => {
    if (err instanceof ApiError) {
      setError(err.message);
      setFields(err.fields);
    } else setError(fallback);
  };
  const save = async (e: Event) => {
    e.preventDefault();
    setError(null);
    setFields({});
    setBusy('save');
    try {
      const body = {
        host: m.host,
        port: m.port,
        seguridad: m.seguridad,
        usuario: m.usuario,
        remitente_nombre: m.remitente_nombre,
        remitente_email: m.remitente_email,
        avisos_a: m.avisos_a,
        password: password || null,
      };
      setM(await put<M>('/admin/settings/mail', body));
      setPassword('');
      setStatus('Guardado. Ahora probá con “Enviar mail de prueba”.');
    } catch (err) {
      fail(err, 'No se pudo guardar.');
    } finally {
      setBusy(null);
    }
  };
  const test = async () => {
    setError(null);
    setFields({});
    setStatus(null);
    setBusy('test');
    try {
      const r = await post<{ enviado_a: string }>('/admin/settings/mail/test', {});
      setStatus(`Mail de prueba enviado a ${r.enviado_a}. Revisá la bandeja de entrada (y la de spam).`);
    } catch (err) {
      fail(err, 'No se pudo enviar el mail de prueba.');
    } finally {
      setBusy(null);
    }
  };

  return (
    <form onSubmit={save} class="flex max-w-3xl flex-col gap-4" noValidate>
      <Card>
        <h2 class="text-h3">Correo saliente</h2>
        <p class="mt-1 text-sm text-ink-muted">
          Desde esta cuenta se envían los avisos de consultas nuevas y la confirmación a cada cliente.
          {m.origen === 'entorno' && ' Todavía no está configurado desde el panel.'}
        </p>
        <details class="mt-3 rounded-md border border-line bg-surface p-3 text-sm">
          <summary class="cursor-pointer font-medium">Cómo configurarlo con Gmail</summary>
          <ol class="mt-2 list-decimal space-y-1 pl-5 text-ink-muted">
            <li>En la cuenta de Google, activá la verificación en 2 pasos (Cuenta de Google → Seguridad).</li>
            <li>
              Entrá a{' '}
              <a
                class="text-primary-700 underline"
                href="https://myaccount.google.com/apppasswords"
                target="_blank"
                rel="noopener noreferrer"
              >
                myaccount.google.com/apppasswords
              </a>
              , creá una contraseña de aplicación llamada “Sitio web” y copiá las 16 letras.
            </li>
            <li>Tocá “Usar Gmail”, pegá esas 16 letras en Contraseña y guardá.</li>
            <li>Tocá “Enviar mail de prueba” y fijate que llegue.</li>
          </ol>
          <Btn size="sm" variant="outline" class="mt-3" onClick={useGmail}>
            Usar Gmail
          </Btn>
        </details>
        <div class="mt-4 grid gap-3 sm:grid-cols-2">
          <TextField
            id="mail-host"
            label="Servidor SMTP"
            value={m.host}
            onInput={(v) => set('host', v.trim())}
            error={fields['host']}
          />
          <TextField
            id="mail-port"
            label="Puerto"
            inputMode="numeric"
            value={String(m.port)}
            onInput={(v) => set('port', Number(v.replace(/\D/g, '')) || 0)}
            error={fields['port']}
          />
          <Field id="mail-sec" label="Seguridad" error={fields['seguridad']}>
            <select
              id="mail-sec"
              class={controlClass}
              value={m.seguridad}
              onChange={(e) => set('seguridad', e.currentTarget.value as MailSecurity)}
            >
              {SECURITY.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </Field>
          <TextField
            id="mail-user"
            label="Usuario"
            optional
            autocomplete="off"
            value={m.usuario ?? ''}
            onInput={(v) => set('usuario', v.trim() || null)}
            hint="En Gmail, la dirección completa de la cuenta."
            error={fields['usuario']}
          />
          <TextField
            id="mail-pass"
            label="Contraseña"
            type="password"
            optional
            autocomplete="new-password"
            value={password}
            onInput={(v) => {
              setStatus(null);
              setPassword(v);
            }}
            hint={
              m.password_guardada
                ? 'Hay una contraseña guardada. Dejalo vacío para conservarla.'
                : 'En Gmail, la contraseña de aplicación de 16 letras.'
            }
            error={fields['password']}
          />
          <TextField
            id="mail-from-name"
            label="Nombre del remitente"
            value={m.remitente_nombre}
            onInput={(v) => set('remitente_nombre', v)}
            error={fields['remitente_nombre']}
          />
          <TextField
            id="mail-from"
            label="Email del remitente"
            type="email"
            value={m.remitente_email}
            onInput={(v) => set('remitente_email', v.trim())}
            hint="En Gmail tiene que ser la misma cuenta del usuario."
            error={fields['remitente_email']}
          />
          <TextField
            id="mail-to"
            label="Recibir avisos de consultas en"
            type="email"
            value={m.avisos_a}
            onInput={(v) => set('avisos_a', v.trim())}
            error={fields['avisos_a']}
          />
        </div>
      </Card>
      <ErrorBox error={error} />
      {status && (
        <p role="status" class="font-medium text-success">
          {status}
        </p>
      )}
      <div class="flex flex-wrap gap-3">
        <Btn type="submit" variant="accent" disabled={busy !== null}>
          {busy === 'save' ? 'Guardando…' : 'Guardar correo'}
        </Btn>
        <Btn variant="outline" onClick={test} disabled={busy !== null || m.origen === 'entorno'}>
          {busy === 'test' ? 'Enviando…' : 'Enviar mail de prueba'}
        </Btn>
      </div>
    </form>
  );
}
