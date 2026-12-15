export function Alert({
  type = 'info',
  children,
}: {
  type?: 'info' | 'success' | 'warning' | 'error'
  children: React.ReactNode
}) {
  if (children === null || children === undefined || children === '') return null
  return <div className={`alert alert--${type}`}>{children}</div>
}
