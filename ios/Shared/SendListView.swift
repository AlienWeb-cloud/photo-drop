import SwiftUI

/// The list of files sent or on their way, used by the app and the Share extension.
struct SendListView: View {
    @ObservedObject var queue: SendQueue

    var body: some View {
        ForEach(queue.items) { item in
            HStack(spacing: 12) {
                icon(item.state)
                    .frame(width: 24)
                VStack(alignment: .leading, spacing: 3) {
                    Text(item.name)
                        .font(.subheadline.weight(.medium))
                        .lineLimit(1)
                        .truncationMode(.middle)
                    detail(item.state)
                }
            }
            .padding(.vertical, 2)
            .accessibilityElement(children: .combine)
        }
    }

    @ViewBuilder private func icon(_ s: SendItem.State) -> some View {
        switch s {
        case .preparing, .waiting: Image(systemName: "clock").foregroundStyle(.secondary)
        case .sending: ProgressView()
        case .saved: Image(systemName: "checkmark.circle.fill").foregroundStyle(.green)
        case .failed: Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
        }
    }

    @ViewBuilder private func detail(_ s: SendItem.State) -> some View {
        switch s {
        case .preparing: Text("Getting ready").font(.caption).foregroundStyle(.secondary)
        case .waiting: Text("Waiting").font(.caption).foregroundStyle(.secondary)
        case .sending(let p): ProgressView(value: p).progressViewStyle(.linear)
        case .saved(let name): Text("On your computer as \(name)").font(.caption).foregroundStyle(.secondary).lineLimit(2)
        case .failed(let why): Text(why).font(.caption).foregroundStyle(.orange).lineLimit(3)
        }
    }
}
