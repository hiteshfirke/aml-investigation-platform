import React, { useEffect, useState } from 'react'
import TransactionFilters from './TransactionFilters'
import TransactionKPIs from './TransactionKPIs'
import TransactionActivityChart from './TransactionActivityChart'
import TransactionTypesChart from './TransactionTypesChart'
import TransactionChannelsChart from './TransactionChannelsChart'
import TransactionTable from './TransactionTable'
import TransactionDrawer from './TransactionDrawer'

export default function TransactionPage() {
  const [summary, setSummary] = useState(null)
  const [activity, setActivity] = useState(null)
  const [types, setTypes] = useState(null)
  const [channels, setChannels] = useState(null)
  const [tableData, setTableData] = useState([])
  const [drawerTx, setDrawerTx] = useState(null)

  useEffect(() => {
    fetch('/transactions_summary.json').then((r) => r.json()).then(setSummary).catch(() => {})
    fetch('/transactions_activity.json').then((r) => r.json()).then(setActivity).catch(() => {})
    fetch('/transaction_types.json').then((r) => r.json()).then(setTypes).catch(() => {})
    fetch('/transaction_channels.json').then((r) => r.json()).then(setChannels).catch(() => {})
    fetch('/transactions_list.json').then((r) => r.json()).then((d) => setTableData(d.rows || [])).catch(() => {})
  }, [])

  return (
    <div className="space-y-6">
      <div className="panel fixed-top">
        <TransactionFilters />
      </div>

      <div className="mt-24 space-y-4">
        <TransactionKPIs summary={summary} />

        <div className="grid gap-6 xl:grid-cols-[1fr_0.6fr]">
          <div className="panel">
            <div className="panel-header"><h2>Transaction activity</h2><span className="chip">Daily volume</span></div>
            <TransactionActivityChart activity={activity} />
          </div>

          <div className="space-y-6">
            <div className="panel">
              <div className="panel-header"><h2>Transaction types</h2><span className="chip">Donut</span></div>
              <TransactionTypesChart types={types} />
            </div>

            <div className="panel">
              <div className="panel-header"><h2>Channel distribution</h2><span className="chip">Channels</span></div>
              <TransactionChannelsChart channels={channels} />
            </div>
          </div>
        </div>

        <div className="panel">
          <div className="panel-header"><h2>Transaction Explorer</h2><span className="chip">Click a row to open the investigation drawer</span></div>
          <TransactionTable rows={tableData} onOpenDrawer={(tx) => setDrawerTx(tx)} />
        </div>

      </div>

      <TransactionDrawer tx={drawerTx} onClose={() => setDrawerTx(null)} />
    </div>
  )
}
