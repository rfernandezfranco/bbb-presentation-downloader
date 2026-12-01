'use strict';

(() => {
  const messages = {
    en: {
      cancelOperation: 'Cancel', cancelling: 'Cancelling…', retryLarger: 'Retry with larger limits',
      confirmLargerLimits: 'Allow up to 128 GiB, 50,000 resources and 48 hours for this operation only?\n\nIndividual media files may reach 64 GiB and other assets 256 MiB. At least 512 MiB of disk space must remain free. Continue only if you trust this recording and have enough space.',
      operationCancelled: 'Operation cancelled. Verified and partial files were preserved. Paste the same link to resume.',
      staleOperation: 'This operation has changed. Refresh the page and try again.',
      limitBytes: 'The total size limit was reached. Your downloaded files were preserved.',
      limitResources: 'This recording requests too many resources. Your downloaded files were preserved.',
      limitDepth: 'This recording links through too many nested resources. Your downloaded files were preserved.',
      limitReferences: 'A recording document contains too many resource links. Your downloaded files were preserved.',
      limitTime: 'The operation reached its time limit. Your downloaded files were preserved.',
      limitSpace: 'The operation stopped to keep 512 MiB of disk space free. Free up space, then try again.',
      limitDocument: 'A recording document exceeds the 16 MiB limit. Ask the recording provider to check it.',
      limitResourceSize: 'A recording file exceeds its size limit. Your downloaded files were preserved.',
      limitPaths: 'This recording contains conflicting or overly complex file paths. Ask the recording provider to check it.',
      limitMetadata: 'The recording inventory is too large. Ask the recording provider to check it.',
      networkConsentRequired: 'This recording needs your approval to connect.',
      networkPolicyRejected: 'This server or redirect is blocked by the connection policy. Use the original HTTPS recording link; approval cannot override blocked destinations.',
      networkPrivate: 'This server is on a private network or on this computer.',
      networkHttp: 'This server uses HTTP without encryption.',
      networkBoth: 'This server is on a private network or on this computer and uses HTTP without encryption.',
      confirmNetworkOrigin: '{reason}\n\nServer: {origin}\n\nAllow this connection for this download only? Continue only if you recognize this server.',
      networkCancelled: 'Download cancelled. No recording resources were requested.',
      startedAt: 'Started: {value}', duration: 'Duration: {value}', dateUnavailable: 'Date unavailable', durationUnavailable: 'Duration unavailable',
      skipToContent: 'Skip to content', libraryLabel: 'Library',
      home: 'BBB Presentation Downloader home', exitApp: 'Exit app',
      eyebrow: 'YOUR RECORDINGS, KEPT CLOSE', heroTitle: 'Save a lesson.', heroSubtitle: 'Keep the whole experience.',
      intro: 'Keep slides, audio, screen sharing and chat together.', offline: 'Watch whenever you want, even without Internet.',
      saveHeading: 'Save a recording', linkLabel: 'BigBlueButton recording link', pasteLink: 'Paste the recording link here',
      saveRecording: 'Save recording', linkHint: 'Use the same link you normally open to watch the recording.',
      savingRecording: 'Saving recording', downloadDetails: 'Download details', libraryHeading: 'Your saved recordings',
      openFolder: 'Open recordings folder', savedAutomatically: 'Saved automatically in', downloadsFolder: 'your Downloads folder',
      emptyTitle: 'Your library starts with a link.', emptyHint: 'Paste a link above to save your first recording.',
      emptyCopies: 'Your copies will appear here, ready to watch or share.', footer: 'Made for keeping and sharing knowledge.',
      localOnly: 'Runs on your computer', savedRecording: 'Saved recording', watch: 'Watch', createZip: 'Create ZIP',
      savedCaption: 'Saved on your computer · Ready to watch offline', incompleteCaption: 'Download incomplete · Paste the same link to try again',
      keepOpen: 'Keep this window open. Your copy is being saved on this computer.',
      closed: 'The application is closed. You can close this tab.', connectionLost: 'The application has stopped. Open it again to continue.',
      requestFailed: 'Could not complete this action. Please try again.', ready: 'Ready to save a recording.',
      preparing: 'Preparing your recording...', preparingZip: 'Creating your ZIP...', downloading: 'Downloading your recording...',
      downloadComplete: 'Your recording is ready to play.', downloadIncomplete: 'Some resources could not be saved. Paste the same link to try again.',
      zipReady: 'Your ZIP is ready in the recordings folder.', saveFailed: 'Could not save the recording. Check the download details and try again.',
      storageFailed: 'Could not save the recording. Check disk space and folder permissions.',
      operationFailed: 'The operation could not finish. Your downloaded files have been preserved.',
      chooseRecording: 'Choose a recording from your library.', waitForOperation: 'Please wait for the current operation to finish.',
      recordingNotReady: 'This recording is incomplete or has been modified. Download it again before playing.',
      folderUnavailable: 'The recording folder is not available yet.', openFolderManually: 'Open the recordings folder using your file manager: {path}',
      reopenApp: 'Please reopen the application and try again.', invalidInput: 'Please enter a recording link or choose a saved recording.',
      invalidLink: 'Please enter a valid BigBlueButton recording link.', waitBeforeExit: 'Please wait for the current operation to finish before exiting.',
      folderAccess: 'The folder or recording is not available. Check folder permissions and try again.',
    },
    es: {
      cancelOperation: 'Cancelar', cancelling: 'Cancelando…', retryLarger: 'Reintentar con límites mayores',
      confirmLargerLimits: '¿Permitir hasta 128 GiB, 50.000 recursos y 48 horas sólo para esta operación?\n\nCada archivo multimedia puede alcanzar 64 GiB y los demás recursos 256 MiB. Deben quedar al menos 512 MiB libres en el disco. Continuá sólo si confiás en esta grabación y tenés espacio suficiente.',
      operationCancelled: 'Operación cancelada. Se conservaron los archivos verificados y parciales. Pegá el mismo enlace para reanudar.',
      staleOperation: 'La operación cambió. Actualizá la página e intentá de nuevo.',
      limitBytes: 'Se alcanzó el límite de tamaño total. Se conservaron los archivos descargados.',
      limitResources: 'Esta grabación solicita demasiados recursos. Se conservaron los archivos descargados.',
      limitDepth: 'Esta grabación enlaza demasiados niveles de recursos. Se conservaron los archivos descargados.',
      limitReferences: 'Un documento de la grabación contiene demasiados enlaces a recursos. Se conservaron los archivos descargados.',
      limitTime: 'La operación alcanzó su límite de tiempo. Se conservaron los archivos descargados.',
      limitSpace: 'La operación se detuvo para mantener 512 MiB libres en el disco. Liberá espacio e intentá de nuevo.',
      limitDocument: 'Un documento de la grabación supera el límite de 16 MiB. Pedile al proveedor que lo revise.',
      limitResourceSize: 'Un archivo de la grabación supera su límite de tamaño. Se conservaron los archivos descargados.',
      limitPaths: 'La grabación contiene rutas de archivos conflictivas o demasiado complejas. Pedile al proveedor que la revise.',
      limitMetadata: 'El inventario de la grabación es demasiado grande. Pedile al proveedor que lo revise.',
      networkConsentRequired: 'Esta grabación necesita tu aprobación para conectarse.',
      networkPolicyRejected: 'Este servidor o redirección está bloqueado por la política de conexión. Usá el enlace HTTPS original; la aprobación no permite destinos bloqueados.',
      networkPrivate: 'Este servidor está en una red privada o en esta computadora.',
      networkHttp: 'Este servidor usa HTTP sin cifrado.',
      networkBoth: 'Este servidor está en una red privada o en esta computadora y usa HTTP sin cifrado.',
      confirmNetworkOrigin: '{reason}\n\nServidor: {origin}\n\n¿Permitir esta conexión sólo para esta descarga? Continuá únicamente si reconocés el servidor.',
      networkCancelled: 'Descarga cancelada. No se solicitaron recursos de la grabación.',
      startedAt: 'Inicio: {value}', duration: 'Duración: {value}', dateUnavailable: 'Fecha no disponible', durationUnavailable: 'Duración no disponible',
      skipToContent: 'Ir al contenido', libraryLabel: 'Biblioteca',
      home: 'Inicio de BBB Presentation Downloader', exitApp: 'Salir de la aplicación',
      eyebrow: 'TUS GRABACIONES, SIEMPRE CERCA', heroTitle: 'Guardá una clase.', heroSubtitle: 'Conservá toda la experiencia.',
      intro: 'Conservá diapositivas, audio, pantalla compartida y chat juntos.', offline: 'Mirá cuando quieras, incluso sin Internet.',
      saveHeading: 'Guardar una grabación', linkLabel: 'Enlace de la grabación de BigBlueButton', pasteLink: 'Pegá aquí el enlace de la grabación',
      saveRecording: 'Guardar grabación', linkHint: 'Usá el mismo enlace que abrís normalmente para ver la grabación.',
      savingRecording: 'Guardando grabación', downloadDetails: 'Detalles de la descarga', libraryHeading: 'Tus grabaciones guardadas',
      openFolder: 'Abrir carpeta de grabaciones', savedAutomatically: 'Se guarda automáticamente en', downloadsFolder: 'tu carpeta de Descargas',
      emptyTitle: 'Tu biblioteca empieza con un enlace.', emptyHint: 'Pegá un enlace arriba para guardar tu primera grabación.',
      emptyCopies: 'Tus copias aparecerán aquí, listas para ver o compartir.', footer: 'Hecho para conservar y compartir conocimiento.',
      localOnly: 'Funciona en tu computadora', savedRecording: 'Grabación guardada', watch: 'Reproducir', createZip: 'Crear ZIP',
      savedCaption: 'Guardada en tu computadora · Lista para ver sin conexión', incompleteCaption: 'Descarga incompleta · Pegá el mismo enlace para reintentar',
      keepOpen: 'Mantené esta ventana abierta. Tu copia se está guardando en esta computadora.',
      closed: 'La aplicación está cerrada. Podés cerrar esta pestaña.', connectionLost: 'La aplicación se detuvo. Abrila de nuevo para continuar.',
      requestFailed: 'No se pudo completar esta acción. Intentá de nuevo.', ready: 'Todo listo para guardar una grabación.',
      preparing: 'Preparando tu grabación...', preparingZip: 'Creando tu ZIP...', downloading: 'Descargando tu grabación...',
      downloadComplete: 'Tu grabación está lista para reproducirse.', downloadIncomplete: 'No se pudieron guardar algunos recursos. Pegá el mismo enlace para reintentar.',
      zipReady: 'Tu ZIP está listo en la carpeta de grabaciones.', saveFailed: 'No se pudo guardar la grabación. Revisá los detalles de la descarga e intentá de nuevo.',
      storageFailed: 'No se pudo guardar la grabación. Revisá el espacio disponible y los permisos de la carpeta.',
      operationFailed: 'La operación no pudo finalizar. Se conservaron los archivos descargados.',
      chooseRecording: 'Elegí una grabación de tu biblioteca.', waitForOperation: 'Esperá a que termine la operación actual.',
      recordingNotReady: 'Esta grabación está incompleta o fue modificada. Descargala de nuevo antes de reproducirla.',
      folderUnavailable: 'La carpeta de la grabación todavía no está disponible.', openFolderManually: 'Abrí la carpeta de grabaciones con tu administrador de archivos: {path}',
      reopenApp: 'Abrí de nuevo la aplicación e intentá otra vez.', invalidInput: 'Ingresá un enlace de grabación o elegí una grabación guardada.',
      invalidLink: 'Ingresá un enlace válido de una grabación de BigBlueButton.', waitBeforeExit: 'Esperá a que termine la operación actual antes de salir.',
      folderAccess: 'La carpeta o grabación no está disponible. Revisá los permisos de la carpeta e intentá de nuevo.',
    },
    pt: {
      cancelOperation: 'Cancelar', cancelling: 'Cancelando…', retryLarger: 'Tentar com limites maiores',
      confirmLargerLimits: 'Permitir até 128 GiB, 50.000 recursos e 48 horas somente para esta operação?\n\nCada arquivo de mídia pode chegar a 64 GiB e os outros recursos a 256 MiB. Pelo menos 512 MiB de espaço em disco devem permanecer livres. Continue somente se você confiar nesta gravação e tiver espaço suficiente.',
      operationCancelled: 'Operação cancelada. Os arquivos verificados e parciais foram preservados. Cole o mesmo link para continuar.',
      staleOperation: 'A operação mudou. Atualize a página e tente novamente.',
      limitBytes: 'O limite de tamanho total foi atingido. Os arquivos baixados foram preservados.',
      limitResources: 'Esta gravação solicita recursos demais. Os arquivos baixados foram preservados.',
      limitDepth: 'Esta gravação contém níveis demais de recursos vinculados. Os arquivos baixados foram preservados.',
      limitReferences: 'Um documento da gravação contém links demais para recursos. Os arquivos baixados foram preservados.',
      limitTime: 'A operação atingiu seu limite de tempo. Os arquivos baixados foram preservados.',
      limitSpace: 'A operação parou para manter 512 MiB livres no disco. Libere espaço e tente novamente.',
      limitDocument: 'Um documento da gravação excede o limite de 16 MiB. Peça ao provedor que o verifique.',
      limitResourceSize: 'Um arquivo da gravação excede seu limite de tamanho. Os arquivos baixados foram preservados.',
      limitPaths: 'A gravação contém caminhos de arquivos conflitantes ou complexos demais. Peça ao provedor que a verifique.',
      limitMetadata: 'O inventário da gravação é grande demais. Peça ao provedor que o verifique.',
      networkConsentRequired: 'Esta gravação precisa da sua aprovação para conectar.',
      networkPolicyRejected: 'Este servidor ou redirecionamento está bloqueado pela política de conexão. Use o link HTTPS original; a aprovação não permite destinos bloqueados.',
      networkPrivate: 'Este servidor está em uma rede privada ou neste computador.',
      networkHttp: 'Este servidor usa HTTP sem criptografia.',
      networkBoth: 'Este servidor está em uma rede privada ou neste computador e usa HTTP sem criptografia.',
      confirmNetworkOrigin: '{reason}\n\nServidor: {origin}\n\nPermitir esta conexão somente para este download? Continue apenas se você reconhecer o servidor.',
      networkCancelled: 'Download cancelado. Nenhum recurso da gravação foi solicitado.',
      startedAt: 'Início: {value}', duration: 'Duração: {value}', dateUnavailable: 'Data indisponível', durationUnavailable: 'Duração indisponível',
      skipToContent: 'Ir para o conteúdo', libraryLabel: 'Biblioteca',
      home: 'Início do BBB Presentation Downloader', exitApp: 'Sair do aplicativo',
      eyebrow: 'SUAS GRAVAÇÕES, SEMPRE POR PERTO', heroTitle: 'Salve uma aula.', heroSubtitle: 'Preserve toda a experiência.',
      intro: 'Mantenha slides, áudio, compartilhamento de tela e chat juntos.', offline: 'Assista quando quiser, mesmo sem Internet.',
      saveHeading: 'Salvar uma gravação', linkLabel: 'Link da gravação do BigBlueButton', pasteLink: 'Cole aqui o link da gravação',
      saveRecording: 'Salvar gravação', linkHint: 'Use o mesmo link que você normalmente abre para assistir à gravação.',
      savingRecording: 'Salvando gravação', downloadDetails: 'Detalhes do download', libraryHeading: 'Suas gravações salvas',
      openFolder: 'Abrir pasta de gravações', savedAutomatically: 'Salvo automaticamente em', downloadsFolder: 'sua pasta de Downloads',
      emptyTitle: 'Sua biblioteca começa com um link.', emptyHint: 'Cole um link acima para salvar sua primeira gravação.',
      emptyCopies: 'Suas cópias aparecerão aqui, prontas para assistir ou compartilhar.', footer: 'Feito para preservar e compartilhar conhecimento.',
      localOnly: 'Funciona no seu computador', savedRecording: 'Gravação salva', watch: 'Assistir', createZip: 'Criar ZIP',
      savedCaption: 'Salva no seu computador · Pronta para assistir sem conexão', incompleteCaption: 'Download incompleto · Cole o mesmo link para tentar novamente',
      keepOpen: 'Mantenha esta janela aberta. Sua cópia está sendo salva neste computador.',
      closed: 'O aplicativo está fechado. Você pode fechar esta aba.', connectionLost: 'O aplicativo parou. Abra-o novamente para continuar.',
      requestFailed: 'Não foi possível concluir esta ação. Tente novamente.', ready: 'Tudo pronto para salvar uma gravação.',
      preparing: 'Preparando sua gravação...', preparingZip: 'Criando seu ZIP...', downloading: 'Baixando sua gravação...',
      downloadComplete: 'Sua gravação está pronta para assistir.', downloadIncomplete: 'Não foi possível salvar alguns recursos. Cole o mesmo link para tentar novamente.',
      zipReady: 'Seu ZIP está pronto na pasta de gravações.', saveFailed: 'Não foi possível salvar a gravação. Confira os detalhes do download e tente novamente.',
      storageFailed: 'Não foi possível salvar a gravação. Confira o espaço disponível e as permissões da pasta.',
      operationFailed: 'A operação não pôde ser concluída. Os arquivos baixados foram preservados.',
      chooseRecording: 'Escolha uma gravação da sua biblioteca.', waitForOperation: 'Aguarde a conclusão da operação atual.',
      recordingNotReady: 'Esta gravação está incompleta ou foi modificada. Baixe-a novamente antes de assistir.',
      folderUnavailable: 'A pasta da gravação ainda não está disponível.', openFolderManually: 'Abra a pasta de gravações no seu gerenciador de arquivos: {path}',
      reopenApp: 'Abra novamente o aplicativo e tente outra vez.', invalidInput: 'Insira um link de gravação ou escolha uma gravação salva.',
      invalidLink: 'Insira um link válido de uma gravação do BigBlueButton.', waitBeforeExit: 'Aguarde a conclusão da operação atual antes de sair.',
      folderAccess: 'A pasta ou gravação não está disponível. Confira as permissões da pasta e tente novamente.',
    },
  };

  function detect(languages, language) {
    const candidates = [...(Array.isArray(languages) ? languages : []), language];
    for (const tag of candidates) {
      if (typeof tag !== 'string') continue;
      const base = tag.toLowerCase().split(/[-_]/)[0];
      if (Object.prototype.hasOwnProperty.call(messages, base)) return base;
    }
    return 'en';
  }

  let language = detect(navigator.languages, navigator.language);
  function t(key, params = {}) {
    const local = messages[language][key];
    const english = messages.en[key];
    const text = typeof local === 'string' ? local : typeof english === 'string' ? english : messages[language].requestFailed;
    return text.replace(/\{(\w+)\}/g, (_, name) => String(params[name] ?? ''));
  }

  function apply(root) {
    root.documentElement.lang = language;
    for (const element of root.querySelectorAll('[data-i18n]')) element.textContent = t(element.dataset.i18n);
    for (const element of root.querySelectorAll('[data-i18n-placeholder]')) element.setAttribute('placeholder', t(element.dataset.i18nPlaceholder));
    for (const element of root.querySelectorAll('[data-i18n-aria-label]')) element.setAttribute('aria-label', t(element.dataset.i18nAriaLabel));
  }

  window.BBBI18n = {messages, detect, t, apply, get language() {return language;},
    refresh() {language = detect(navigator.languages, navigator.language);}};
})();
