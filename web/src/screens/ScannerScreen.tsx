import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Html5Qrcode } from 'html5-qrcode'
import { useNavigate } from 'react-router-dom'

import { getErrorMessage } from '../api/errors'
import { lookupBarcode } from '../api/endpoints'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { Input } from '../components/ui/Input'
import { Spinner } from '../components/ui/Spinner'

const SCAN_DEBOUNCE_MS = 2_000
const SCANNER_ELEMENT_ID = 'scanner'

export function ScannerScreen() {
  const navigate = useNavigate()
  const scannerRef = useRef<Html5Qrcode | null>(null)
  const lastScanRef = useRef(0)
  const [manualCode, setManualCode] = useState('')
  const [cameraError, setCameraError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notFoundCode, setNotFoundCode] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const handleCode = useCallback(
    async (code: string) => {
      const value = code.trim()
      if (value === '') return
      const now = Date.now()
      if (now - lastScanRef.current < SCAN_DEBOUNCE_MS) return
      lastScanRef.current = now
      setBusy(true)
      setError(null)
      setNotFoundCode(null)
      try {
        const product = await lookupBarcode(value)
        navigate(`/products/${product.id}`)
      } catch (err) {
        setError(getErrorMessage(err))
        setNotFoundCode(value)
      } finally {
        setBusy(false)
      }
    },
    [navigate],
  )

  useEffect(() => {
    let cancelled = false
    const scanner = new Html5Qrcode(SCANNER_ELEMENT_ID)
    scannerRef.current = scanner

    async function start() {
      try {
        setCameraError(null)
        await scanner.start(
          { facingMode: 'environment' },
          { fps: 10, qrbox: { width: 250, height: 250 } },
          (decodedText) => {
            void handleCode(decodedText)
          },
          () => undefined,
        )
        if (cancelled) {
          await scanner.stop().catch(() => undefined)
          scanner.clear()
        }
      } catch (err) {
        if (!cancelled) {
          setCameraError(`Камера недоступна: ${getErrorMessage(err)}`)
        }
      }
    }

    void start()

    return () => {
      cancelled = true
      scannerRef.current = null
      void (async () => {
        try {
          if (scanner.isScanning) {
            await scanner.stop()
          }
        } catch {
          // ignore stop errors during unmount
        } finally {
          scanner.clear()
        }
      })()
    }
  }, [handleCode])

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    void handleCode(manualCode)
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Сканер штрих-кода</h1>
        </div>
      </div>
      <Card>
        <p className="muted scanner-intro">
          При открытии сканера запрашивается доступ к камере. Наведите камеру на штрих-код или
          введите его вручную. После скана откроется карточка товара.
        </p>
        <div id={SCANNER_ELEMENT_ID} className="scanner-view" />
        {cameraError && <Alert type="warning">{cameraError}</Alert>}
        <form className="stack scanner-form" onSubmit={handleSubmit}>
          <label className="field">
            <span className="field__label">Ручной ввод штрих-кода</span>
            <Input
              value={manualCode}
              onChange={(event) => setManualCode(event.target.value)}
              placeholder="Например, 4600000000001"
              inputMode="numeric"
            />
          </label>
          <Button className="btn--highlight" type="submit" disabled={busy || manualCode.trim() === ''}>
            {busy ? 'Поиск…' : 'Найти товар'}
          </Button>
        </form>
        {busy && <Spinner label="Ищем товар…" />}
        {error && <Alert type="error">{error}</Alert>}
        {notFoundCode !== null && (
          <Alert type="warning">
            Товар с кодом {notFoundCode} не найден. Можно принять его как новый.
            <Button
              variant="ghost"
              onClick={() => navigate(`/inventory?barcode=${encodeURIComponent(notFoundCode)}&operation=receiving`)}
            >
              Принять товар
            </Button>
          </Alert>
        )}
      </Card>
    </>
  )
}
