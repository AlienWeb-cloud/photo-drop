import PhotosUI
import SwiftUI
import UniformTypeIdentifiers

struct ContentView: View {
    @ObservedObject var queue: SendQueue
    @ObservedObject var settings: LinkSettings
    @State private var picks: [PhotosPickerItem] = []
    @State private var showCamera = false
    @State private var showSetup = false
    @State private var status: Status = .checking

    enum Status: Equatable { case checking, connected(String), failed(String) }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    statusRow
                }
                Section {
                    if UIImagePickerController.isSourceTypeAvailable(.camera) {
                        Button { showCamera = true } label: {
                            Label("Take a photo or video", systemImage: "camera.fill")
                                .font(.headline)
                                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        }
                    }
                    PhotosPicker(selection: $picks, matching: .any(of: [.images, .videos]),
                                 preferredItemEncoding: .current) {
                        Label("Choose photos and videos", systemImage: "photo.on.rectangle.angled")
                            .font(.headline)
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    }
                } footer: {
                    Text("You can also share straight from Photos, Files or Camera: tap Share, then Photo Drop.")
                }
                if !queue.items.isEmpty {
                    Section {
                        SendListView(queue: queue)
                    } header: {
                        HStack {
                            Text("Sent")
                            Spacer()
                            if !queue.isBusy {
                                Button("Clear") { queue.clearFinished() }.font(.caption)
                            }
                        }
                    }
                }
            }
            .navigationTitle("Photo Drop")
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button { showSetup = true } label: { Image(systemName: "qrcode") }
                        .accessibilityLabel("Change computer")
                }
            }
            .refreshable { await check() }
            .task(id: settings.link) { await check() }
            .onChange(of: picks) { _, new in
                guard !new.isEmpty else { return }
                for item in new { load(item) }
                picks = []
            }
            .fullScreenCover(isPresented: $showCamera) {
                CameraPicker { file in
                    if let file { queue.add(file) } else { queue.fail(queue.reserve("Camera"), "Could not save what the camera took. Try again.") }
                }
                    .ignoresSafeArea()
            }
            .sheet(isPresented: $showSetup) {
                NavigationStack { SetupView(settings: settings, onDone: { showSetup = false }) }
            }
        }
    }

    @ViewBuilder private var statusRow: some View {
        HStack(spacing: 12) {
            switch status {
            case .checking:
                ProgressView()
                Text("Looking for your computer…")
            case .connected(let host):
                Image(systemName: "desktopcomputer").foregroundStyle(.green)
                VStack(alignment: .leading) {
                    Text("Connected").font(.headline)
                    Text(host).font(.caption).foregroundStyle(.secondary)
                }
            case .failed(let why):
                Image(systemName: "wifi.exclamationmark").foregroundStyle(.orange)
                VStack(alignment: .leading, spacing: 4) {
                    Text(why).font(.subheadline)
                    Button("Try again") { Task { await check() } }.font(.subheadline.weight(.semibold))
                }
            }
        }
        .padding(.vertical, 4)
    }

    private func check() async {
        guard let link = settings.link else { return }
        status = .checking
        do {
            let version = try await DropClient(base: link).ping()
            status = .connected("\(link.host ?? "") · \(version)")
        } catch {
            status = .failed(error.localizedDescription)
        }
    }

    private func load(_ item: PhotosPickerItem) {
        let isMovie = item.supportedContentTypes.contains { $0.conforms(to: .movie) }
        let id = queue.reserve(isMovie ? "Video" : "Photo")
        Task {
            do {
                let file: PreparedFile?
                if isMovie {
                    file = try await item.loadTransferable(type: PickedMovie.self)?.file
                } else {
                    file = try await item.loadTransferable(type: PickedImage.self)?.file
                }
                guard let file else { throw DropError(message: "Could not read this item.") }
                queue.ready(id, file)
            } catch {
                queue.fail(id, (error as? DropError)?.message ?? "Could not read this item. If it is in iCloud, open it in Photos first.")
            }
        }
    }
}

/// Copies a picked file into our temp folder, keeping its original format (HEIC, MOV).
private func importPicked(_ received: ReceivedTransferredFile, fallback: UTType, stem: String) throws -> PreparedFile {
    let type = UTType(filenameExtension: received.file.pathExtension) ?? fallback
    guard let name = DropFiles.uploadName(original: received.file.lastPathComponent, type: type, fallbackStem: stem)
            ?? DropFiles.uploadName(original: nil, type: fallback, fallbackStem: stem) else {
        throw DropError(message: "Not a photo or video the computer takes.")
    }
    return try ItemLoader.copy(received.file, name: name)
}

struct PickedImage: Transferable {
    let file: PreparedFile
    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(importedContentType: .image) { received in
            PickedImage(file: try importPicked(received, fallback: .jpeg, stem: "photo"))
        }
    }
}

struct PickedMovie: Transferable {
    let file: PreparedFile
    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(importedContentType: .movie) { received in
            PickedMovie(file: try importPicked(received, fallback: .quickTimeMovie, stem: "video"))
        }
    }
}
