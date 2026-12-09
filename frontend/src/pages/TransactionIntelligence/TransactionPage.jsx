import React, { useEffect, useState } from 'react'
import TransactionFilters from './TransactionFilters'
import TransactionKPIs from './TransactionKPIs'
import TransactionActivityChart from './TransactionActivityChart'
import TransactionTypesChart from './TransactionTypesChart'
import TransactionChannelsChart from './TransactionChannelsChart'
import TransactionTable from './TransactionTable'
import TransactionDrawer from './TransactionDrawer'
import { BANK_EMPTY, getJSON } from '../../api'

export default function TransactionPage({ timeWindow, focus = null }) {
  const [summary, setSummary] = useState(null)
  const [activity, setActivity] = useState(null)
  const [filterOptions, setFilterOptions] = useState(null)
  const [types, setTypes] = useState(null)
  const [channels, setChannels] = useState(null)
  const [tableData, setTableData] = useState([])
  const [page, setPage] = useState(0)
  const [pageSize, setPageSize] = useState(100)
  const [totalTransactions, setTotalTransactions] = useState(0)
  const [hasMore, setHasMore] = useState(false)
  const [filters, setFilters] = useState({ search: '', date_range: '', country: '', transaction_type: '' })
  const [appliedFilters, setAppliedFilters] = useState(filters)
  const [drawerTx, setDrawerTx] = useState(null)

  // A header search opens this page filtered to what was searched.
  useEffect(() => {
    if (!focus) return
    const searched = { search: focus.query, date_range: '', country: '', transaction_type: '' }
    setFilters(searched)
    setAppliedFilters(searched)
    setPage(0)
  }, [focus])

  useEffect(() => {
    const load = (path, set) => getJSON(path, { window: timeWindow }).then(set).catch(() => set(null))
    load('/transactions/summary', setSummary)
    load('/transactions/activity', setActivity)
    load('/transactions/filters', setFilterOptions)
    load('/transactions/types', setTypes)
    load('/transactions/channels', setChannels)
  }, [timeWindow])

  useEffect(() => {
    const offset = page * pageSize
    getJSON('/transactions/list', { window: timeWindow, limit: pageSize, offset, ...appliedFilters })
      .then((d) => {
        setTableData(d.rows || [])
        setTotalTransactions(d.total || 0)
        setHasMore(Boolean(d.has_more))
      })
      .catch(() => {
        setTableData([])
        setTotalTransactions(0)
        setHasMore(false)
      })
  }, [page, pageSize, appliedFilters, timeWindow])

  const firstRow = totalTransactions === 0 ? 0 : page * pageSize + 1
  const lastRow = Math.min((page + 1) * pageSize, totalTransactions)

  return (
    <div className="space-y-6">
      <div className="panel fixed-top">
        <TransactionFilters
          filters={filters}
          options={filterOptions}
          onChange={(changes) => setFilters((current) => ({ ...current, ...changes }))}
          onApply={() => {
            setPage(0)
            setAppliedFilters(filters)
          }}
        />
      </div>

      <div className="mt-24 space-y-4">
        {summary && !summary.total && <div className="rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-600">{BANK_EMPTY}</div>}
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
          <div className="panel-header">
            <h2>Transaction Explorer</h2>
            <span className="chip">
              {totalTransactions.toLocaleString()} transactions · showing {firstRow.toLocaleString()}-{lastRow.toLocaleString()}
            </span>
          </div>
          <TransactionTable rows={tableData} onOpenDrawer={(tx) => setDrawerTx(tx)} />
          <div className="flex items-center justify-between border-t p-3">
            <label className="text-sm">
              Rows per page{' '}
              <select
                className="input"
                value={pageSize}
                onChange={(event) => {
                  setPageSize(Number(event.target.value))
                  setPage(0)
                }}
              >
                <option value={50}>50</option>
                <option value={100}>100</option>
                <option value={500}>500</option>
                <option value={1000}>1,000</option>
              </select>
            </label>
            <div className="flex items-center gap-2">
              <button className="btn" disabled={page === 0} onClick={() => setPage((value) => value - 1)}>
                Previous
              </button>
              <span className="text-sm">Page {page + 1}</span>
              <button className="btn" disabled={!hasMore} onClick={() => setPage((value) => value + 1)}>
                Next
              </button>
            </div>
          </div>
        </div>

      </div>

      <TransactionDrawer tx={drawerTx} onClose={() => setDrawerTx(null)} />
    </div>
  )
}
