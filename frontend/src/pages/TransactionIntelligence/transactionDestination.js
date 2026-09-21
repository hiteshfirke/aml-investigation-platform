export function getTransactionDestination(transaction) {
  if (transaction.receiver_account_id) {
    return { label: 'Account', value: transaction.receiver_account_id }
  }
  if (transaction.beneficiary_id) {
    return { label: 'Beneficiary', value: transaction.beneficiary_id }
  }
  if (transaction.company_id) {
    return { label: 'Company', value: transaction.company_id }
  }
  if (transaction.merchant_id) {
    return { label: 'Merchant', value: transaction.merchant_id }
  }
  return { label: 'Destination', value: '—' }
}
