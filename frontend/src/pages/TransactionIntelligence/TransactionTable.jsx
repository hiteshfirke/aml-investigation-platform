import React from 'react'

export default function TransactionTable({ rows = [], onOpenDrawer = () => {} }) {
  return (
    <div className="overflow-x-auto">
      <table className="data-table w-full">
        <thead>
          <tr>
            <th>TX ID</th>
            <th>Sender</th>
            <th>Receiver</th>
            <th>Amount</th>
            <th>Type</th>
            <th>Channel</th>
            <th>Country</th>
            <th>Timestamp</th>
            <th>Risk</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.transaction_id} onClick={() => onOpenDrawer(r)} style={{ cursor: 'pointer' }}>
              <td>{r.transaction_id}</td>
              <td>{r.sender_account_id}</td>
              <td>{r.receiver_account_id}</td>
              <td>₹{Number(r.amount).toLocaleString()}</td>
              <td>{r.transaction_type}</td>
              <td>{r.channel}</td>
              <td>{r.sender_country}</td>
              <td>{new Date(r.timestamp).toLocaleString()}</td>
              <td>{r.risk}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
