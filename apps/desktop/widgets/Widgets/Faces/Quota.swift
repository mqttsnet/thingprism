import SwiftUI

/// One account: what is left, and when there will be more.
struct QuotaFace: View {
  let board: Board
  let account: Content.Account
  let wide: Bool

  private var standing: Standing { board.content.standing(account, board.texts) }

  var body: some View {
    if standing.left == nil { number } else if wide { medium } else { small }
  }

  /// Of an account that has no percentage: a balance, or what it used today.
  private var number: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack(spacing: 7) {
        Logo(vendor: account.vendor, size: 20)
        Name(board: board, name: account.name, otherwise: account.vendorName).font(.system(size: 14, weight: .semibold))
      }
      .lineLimit(1)
      Figure(value: standing.value, unit: standing.unit, size: 34)
      Spacer(minLength: 0)
      Foot(board: board, note: standing.note, pressing: standing.pressing)
    }
    .frame(maxWidth: .infinity, alignment: .leading)
    .accessibilityElement(children: .combine)
  }

  private var small: some View {
    VStack(alignment: .leading, spacing: 0) {
      HStack(alignment: .top) {
        Ring(left: standing.left, tint: board.tint(account, standing.level)) { Logo(vendor: account.vendor, size: 20) }
          .frame(width: 58, height: 58)
        Spacer(minLength: 6)
        Figure(value: standing.value, unit: standing.unit, size: 22)
      }
      Spacer(minLength: 0)
      Name(board: board, name: account.name, otherwise: account.vendorName).font(.system(size: 14, weight: .semibold)).lineLimit(1)
      Foot(board: board, note: standing.note, pressing: standing.pressing)
    }
    .accessibilityElement(children: .combine)
  }

  private var medium: some View {
    HStack(spacing: 18) {
      Ring(left: standing.left, tint: board.tint(account, standing.level), width: 8) {
        Figure(value: standing.value, unit: standing.unit, size: 25).padding(.horizontal, 14)
      }
      .frame(width: 100, height: 100)

      VStack(alignment: .leading, spacing: 9) {
        HStack(spacing: 6) {
          Logo(vendor: account.vendor, size: 16)
          Name(board: board, name: account.name, otherwise: account.vendorName).font(.system(size: 14, weight: .semibold)).layoutPriority(1)
          Spacer(minLength: 4)
          beside.font(.system(size: 12)).foregroundStyle(.secondary)
        }
        .lineLimit(1)
        ForEach(Array(account.quotas.prefix(2).enumerated()), id: \.offset) { _, quota in
          VStack(alignment: .leading, spacing: 3) {
            HStack {
              Text(quota.label)
              Spacer()
              Text("\(percent(quota.left))%").fontWeight(.semibold).monospacedDigit().contentTransition(.numericText())
            }
            .font(.system(size: 12))
            Bar(left: quota.left, tint: board.tint(account, board.content.level(quota.left)))
            if let date = quota.resetsAt { board.back(date).font(.system(size: 11)).foregroundStyle(.secondary) }
          }
        }
      }
    }
    .accessibilityElement(children: .combine)
  }

  /// What the lines below do not say: from when they are, or that somebody has to do something.
  @ViewBuilder private var beside: some View {
    if board.asOf != nil || ![.ok, .low, .out].contains(account.state) {
      Foot(board: board, note: standing.note, pressing: standing.pressing)
    } else {
      Text(account.use.flatMap { $0.isEmpty ? nil : $0 } ?? (board.content.locked ? "" : account.vendorName))
    }
  }
}
