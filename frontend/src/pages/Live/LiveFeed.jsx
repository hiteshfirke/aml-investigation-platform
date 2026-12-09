import { emptyText, inr } from '../../api'

export default function LiveFeed({ tick, running }) {
  const rows = tick?.recent || []
  return (
    <div className="panel">
      <div className="panel-header">
        <h2>Live transactions</h2>
        <span className="chip">{tick ? `${inr.format(tick.volume_inr)} in the last tick` : 'Connecting…'}</span>
      </div>
      {rows.length ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase tracking-wide text-slate-400">
              <tr><th className="p-2">Time</th><th className="p-2">From → To</th><th className="p-2">Type</th><th className="p-2">Channel</th><th className="p-2 text-right">Amount</th></tr>
            </thead>
            <tbody>
              {rows.map((tx) => (
                <tr key={tx.transaction_id} className="border-t border-slate-100">
                  <td className="p-2 text-slate-500">{String(tx.timestamp).slice(11, 19)}</td>
                  <td className="p-2 font-mono text-xs">{tx.sender_account_id || '—'} → {tx.receiver_account_id || '—'}</td>
                  <td className="p-2">{tx.transaction_type}</td>
                  <td className="p-2">{tx.channel}</td>
                  <td className="p-2 text-right font-medium">{inr.format(tx.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <div className="text-sm text-slate-500">{running ? 'Waiting for transactions…' : emptyText(false)}</div>}
    </div>
  )
}
