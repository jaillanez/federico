import { useEffect, useState } from 'preact/hooks';
import { ApiError, del, get, patch, post, upload, type Client } from '../api';
import { Badge, Btn, Card, Empty, ErrorBox, PageTitle, Spinner } from '../ui';
import { TextField } from '../../forms/fields';
import { notifyPublicChange } from '../AdminApp';

export default function Clients() {
  const [items, setItems] = useState<Client[] | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = () => get<Client[]>('/admin/clients').then(setItems, (e: Error) => setError(e.message));
  useEffect(() => void load(), []);
  const done = () => {
    setEditing(null);
    void load();
  };
  return (
    <>
      <PageTitle
        actions={
          <Btn variant="accent" onClick={() => setEditing('nuevo')}>
            + Nuevo cliente
          </Btn>
        }
      >
        Clientes
      </PageTitle>
      <p class="mb-4 text-sm text-ink-muted">
        Se muestran en el inicio: primero los que tienen logo y después los nombres. Publicá solo empresas que estén de
        acuerdo con aparecer.
      </p>
      <ErrorBox error={error} />
      {editing === 'nuevo' && <Editor onDone={done} />}
      {!items ? (
        <Spinner />
      ) : items.length === 0 && editing !== 'nuevo' ? (
        <Empty>Todavía no hay clientes.</Empty>
      ) : (
        <ul class="mt-3 flex flex-col gap-3">
          {items.map((c) => (
            <li key={c.id}>
              {editing === c.id ? (
                <Editor item={c} onDone={done} />
              ) : (
                <Card>
                  <div class="flex flex-wrap items-center justify-between gap-3">
                    <div class="flex min-w-0 items-center gap-4">
                      {c.logo_url ? (
                        <img src={c.logo_url} alt="" width="96" height="48" class="h-12 w-24 object-contain" />
                      ) : (
                        <span class="flex h-12 w-24 items-center justify-center text-xs text-ink-muted">Sin logo</span>
                      )}
                      <p class="font-semibold">{c.nombre}</p>
                    </div>
                    <div class="flex items-center gap-2">
                      <Badge tone={c.publicado ? 'bg-green-50 text-success ring-green-200' : undefined}>
                        {c.publicado ? 'Publicado' : 'Oculto'}
                      </Badge>
                      <Btn size="sm" variant="outline" onClick={() => setEditing(c.id)}>
                        Editar
                      </Btn>
                    </div>
                  </div>
                </Card>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function Editor({ item, onDone }: { item?: Client; onDone: () => void }) {
  const [nombre, setNombre] = useState(item?.nombre ?? '');
  const [publicado, setPublicado] = useState(item?.publicado ?? false);
  const [logo, setLogo] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const save = async (e: Event) => {
    e.preventDefault();
    const body = { nombre: nombre.trim(), publicado };
    try {
      const c = item
        ? await patch<Client>(`/admin/clients/${item.id}`, body)
        : await post<Client>('/admin/clients', body);
      if (logo) {
        const fd = new FormData();
        fd.append('file', logo);
        await upload(`/admin/clients/${c.id}/logo`, fd);
      }
      if (c.publicado || item?.publicado) notifyPublicChange();
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'No se pudo guardar.');
    }
  };
  return (
    <Card>
      <form onSubmit={save} class="grid gap-3 sm:grid-cols-2" noValidate>
        <div class="sm:col-span-2">
          <TextField
            id={`${item?.id ?? 'nuevo'}-nombre`}
            label="Nombre de la empresa"
            value={nombre}
            onInput={setNombre}
            maxLength={160}
          />
        </div>
        <label class="flex flex-col gap-1.5 text-sm font-medium">
          Logo (opcional, mejor con fondo blanco)
          <input
            type="file"
            accept="image/jpeg,image/png,image/webp"
            class="text-sm"
            onChange={(e) => setLogo(e.currentTarget.files?.[0] ?? null)}
          />
        </label>
        <label class="flex min-h-11 items-center gap-3 font-semibold">
          <input
            type="checkbox"
            class="size-5 accent-primary-600"
            checked={publicado}
            onChange={(e) => setPublicado(e.currentTarget.checked)}
          />
          Publicado
        </label>
        <div class="sm:col-span-2">
          <ErrorBox error={error} />
        </div>
        <div class="flex flex-wrap gap-2 sm:col-span-2">
          <Btn type="submit">Guardar</Btn>
          <Btn variant="outline" onClick={onDone}>
            Cancelar
          </Btn>
          {item && (
            <Btn
              variant="danger"
              onClick={async () => {
                if (!confirm('¿Borrar este cliente?')) return;
                try {
                  await del(`/admin/clients/${item.id}`);
                  if (item.publicado) notifyPublicChange();
                  onDone();
                } catch (err) {
                  setError(err instanceof ApiError ? err.message : 'No se pudo borrar.');
                }
              }}
            >
              Borrar
            </Btn>
          )}
        </div>
      </form>
    </Card>
  );
}
