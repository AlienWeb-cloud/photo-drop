import AVFoundation
import SwiftUI

/// Connects the phone to the computer: scan the QR code Photo Drop shows there, or paste its link.
struct SetupView: View {
    @ObservedObject var settings: LinkSettings
    var onDone: (() -> Void)? = nil
    @State private var typed = ""
    @State private var scanning = false
    @State private var error: String?
    @State private var checking = false

    var body: some View {
        let content = List {
            Section {
                VStack(alignment: .leading, spacing: 10) {
                    Image(systemName: "photo.badge.arrow.down")
                        .font(.system(size: 44))
                        .foregroundStyle(.tint)
                    Text("Send photos to your computer")
                        .font(.title2.bold())
                    Text("Open Photo Drop on your computer. It shows a QR code and a link. Your phone and computer must be on the same Wi-Fi.")
                        .foregroundStyle(.secondary)
                }
                .padding(.vertical, 8)
            }
            Section {
                if UIImagePickerController.isSourceTypeAvailable(.camera) {
                    Button { scanning = true } label: {
                        Label("Scan the QR code", systemImage: "qrcode.viewfinder")
                            .font(.headline)
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    }
                }
                PasteButton(payloadType: String.self) { strings in
                    if let s = strings.first { Task { @MainActor in typed = s; await connect(s) } }
                }
                .labelStyle(.titleAndIcon)
            }
            Section {
                TextField("Link shown on your computer", text: $typed)
                    .keyboardType(.URL)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .submitLabel(.go)
                    .onSubmit { Task { await connect(typed) } }
                Button {
                    Task { await connect(typed) }
                } label: {
                    if checking { ProgressView() } else { Text("Connect") }
                }
                .disabled(typed.trimmingCharacters(in: .whitespaces).isEmpty || checking)
            } header: {
                Text("Or type the link")
            } footer: {
                if let error { Text(error).foregroundStyle(.orange) }
            }
            if settings.link != nil {
                Section {
                    Text(settings.link?.absoluteString ?? "").font(.caption).foregroundStyle(.secondary)
                } header: {
                    Text("Connected now to")
                }
            }
        }
        .sheet(isPresented: $scanning) {
            QRScannerView { code in
                scanning = false
                typed = code
                Task { await connect(code) }
            }
            .ignoresSafeArea()
        }

        if let onDone {
            content
                .navigationTitle("Computer")
                .navigationBarTitleDisplayMode(.inline)
                .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Close", action: onDone) } }
        } else {
            content
        }
    }

    /// Checks the link really opens Photo Drop, then saves it. A link that looks right but
    /// cannot be reached right now is saved anyway, so a sleeping computer does not block setup.
    private func connect(_ text: String) async {
        error = nil
        guard let url = DropConfig.normalise(text) else {
            error = "That is not a Photo Drop link. It looks like http://192.168.1.20:8790/AbCd12/"
            return
        }
        checking = true
        defer { checking = false }
        do {
            _ = try await DropClient(base: url).ping()
        } catch let e as DropError where e.message.hasPrefix("That link") {
            error = e.message
            return
        } catch {
            // Not reachable now (Wi-Fi, local network permission prompt). Keep the link.
        }
        settings.save(url)
        onDone?()
    }
}

/// Camera view that reports the first QR code it sees.
struct QRScannerView: UIViewControllerRepresentable {
    let found: (String) -> Void

    func makeUIViewController(context: Context) -> ScannerController {
        let c = ScannerController()
        c.found = found
        return c
    }

    func updateUIViewController(_ controller: ScannerController, context: Context) {}

    final class ScannerController: UIViewController, AVCaptureMetadataOutputObjectsDelegate {
        var found: ((String) -> Void)?
        private let session = AVCaptureSession()
        private var done = false

        override func viewDidLoad() {
            super.viewDidLoad()
            view.backgroundColor = .black
            switch AVCaptureDevice.authorizationStatus(for: .video) {
            case .authorized:
                configure()
            case .notDetermined:
                AVCaptureDevice.requestAccess(for: .video) { ok in
                    DispatchQueue.main.async { ok ? self.configure() : self.showDenied() }
                }
            default:
                showDenied()
            }
        }

        private func showDenied() {
            showMessage("Camera access is off for Photo Drop. Turn it on in Settings, or close this and paste the link instead.")
        }

        private func configure() {
            guard let device = AVCaptureDevice.default(for: .video),
                  let input = try? AVCaptureDeviceInput(device: device),
                  session.canAddInput(input) else { return showMessage("The camera is not available. Close this and paste the link instead.") }
            session.addInput(input)
            let output = AVCaptureMetadataOutput()
            guard session.canAddOutput(output) else { return showMessage("The camera is not available. Close this and paste the link instead.") }
            session.addOutput(output)
            output.setMetadataObjectsDelegate(self, queue: .main)
            output.metadataObjectTypes = [.qr]
            let preview = AVCaptureVideoPreviewLayer(session: session)
            preview.videoGravity = .resizeAspectFill
            preview.frame = view.layer.bounds
            view.layer.addSublayer(preview)
            showMessage("Point at the QR code on your computer")
            let s = session
            DispatchQueue.global(qos: .userInitiated).async { s.startRunning() }
        }

        override func viewDidLayoutSubviews() {
            super.viewDidLayoutSubviews()
            view.layer.sublayers?.compactMap { $0 as? AVCaptureVideoPreviewLayer }.forEach { $0.frame = view.layer.bounds }
        }

        override func viewWillDisappear(_ animated: Bool) {
            super.viewWillDisappear(animated)
            let s = session
            DispatchQueue.global(qos: .userInitiated).async { s.stopRunning() }
        }

        func metadataOutput(_ output: AVCaptureMetadataOutput, didOutput objects: [AVMetadataObject],
                            from connection: AVCaptureConnection) {
            guard !done,
                  let code = objects.compactMap({ ($0 as? AVMetadataMachineReadableCodeObject)?.stringValue }).first,
                  DropConfig.normalise(code) != nil else { return }
            done = true
            UINotificationFeedbackGenerator().notificationOccurred(.success)
            found?(code)
        }

        private func showMessage(_ text: String) {
            let label = UILabel()
            label.text = text
            label.textColor = .white
            label.font = .preferredFont(forTextStyle: .headline)
            label.textAlignment = .center
            label.numberOfLines = 0
            label.backgroundColor = UIColor.black.withAlphaComponent(0.55)
            label.translatesAutoresizingMaskIntoConstraints = false
            view.addSubview(label)
            NSLayoutConstraint.activate([
                label.leadingAnchor.constraint(equalTo: view.leadingAnchor),
                label.trailingAnchor.constraint(equalTo: view.trailingAnchor),
                label.bottomAnchor.constraint(equalTo: view.safeAreaLayoutGuide.bottomAnchor),
                label.heightAnchor.constraint(greaterThanOrEqualToConstant: 64),
            ])
        }
    }
}
