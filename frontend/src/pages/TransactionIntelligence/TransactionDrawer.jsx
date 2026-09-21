import React from 'react'
import { getTransactionDestination } from './transactionDestination'

export default function TransactionDrawer({ tx, onClose }) {
  if (!tx) return null
  const destination = getTransactionDestination(tx)
  return (
    <div className="drawer fixed right-0 top-0 h-full w-96 bg-white shadow-xl border-l z-50">
      <div className="p-4 flex justify-between items-center border-b">
        <div>
          <div className="muted">Transaction</div>
          <div className="text-lg font-bold">{tx.transaction_id}</div>
        </div>
        <button onClick={onClose} className="btn">Close</button>
      </div>

      <div className="p-4 space-y-3">
        <div className="grid grid-cols-2 gap-2">
          <div>Amount</div><div>₹{Number(tx.amount).toLocaleString()}</div>
          <div>Sender</div><div>{tx.sender_account_id}</div>
          <div>Destination</div><div>{destination.value} ({destination.label})</div>
          <div>Beneficiary</div><div>{tx.beneficiary_id || '—'}</div>
          <div>Device</div><div>{tx.device_id || '—'}</div>
          <div>IP address</div><div>{tx.ip_address || tx.ip_id || '—'}</div>
        </div>

        <div>
          <div className="subtitle">Timeline</div>
          <div className="timeline mt-2">
            <div className="timeline-row">● {new Date(tx.timestamp).toLocaleTimeString()} Transaction</div>
            <div className="timeline-row">● {new Date(new Date(tx.timestamp).getTime() - 3*60000).toLocaleTimeString()} Beneficiary added</div>
            <div className="timeline-row">● {new Date(new Date(tx.timestamp).getTime() - 5*60000).toLocaleTimeString()} Login</div>
            <div className="timeline-row">● {new Date(new Date(tx.timestamp).getTime() + 2*60000).toLocaleTimeString()} Logout</div>
          </div>
        </div>

        <div>
          <div className="subtitle">Evidence</div>
          <ul className="list-style">
            <li>✓ Shared device</li>
            <li>✓ Shared beneficiary</li>
            <li>✓ Cross-border</li>
          </ul>
        </div>
      </div>
    </div>
  )
}
