// Aviso flotante cuando el backend tarda en responder (arranque en frío de
// AWS Lambda). Así la pantalla explica la espera en vez de parecer colgada.

import { useEffect, useState } from "react"
import { alCambiarServidorLento } from "@/lib/api"

export default function AvisoServidor() {
  const [lento, setLento] = useState(false)

  useEffect(() => alCambiarServidorLento(setLento), [])

  if (!lento) return null

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed bottom-4 left-1/2 -translate-x-1/2 z-50 flex items-center gap-3 rounded-md border border-brand/30 bg-cream px-4 py-3 text-sm text-text-dark shadow-sm"
    >
      <span className="size-2.5 rounded-full bg-estado-encola animate-pulse" aria-hidden />
      <span>
        Despertando el servidor… la primera carga puede tardar unos segundos.
      </span>
    </div>
  )
}
