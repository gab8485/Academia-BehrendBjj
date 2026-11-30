const api = `${API_BASE}/modalidades`;
const dias = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"];

function elemento(tag, classe, texto) {
    const no = document.createElement(tag);
    if (classe) no.className = classe;
    if (texto) no.textContent = texto;
    return no;
}

function pagina(slug) {
    return servidorLocal ? `/modalidade.html?modalidade=${encodeURIComponent(slug)}` : `/modalidades/${encodeURIComponent(slug)}`;
}

function midia(slug, tipo) {
    return `${api}/${encodeURIComponent(slug)}/midia/${tipo}`;
}

function link(texto, href, classe) {
    const alvo = elemento("a", classe, texto);
    alvo.href = href;
    return alvo;
}

function mostrarHorarios(item) {
    const lista = elemento("dl");
    for (const [dia, nome] of dias.entries()) {
        const horarios = item.horarios.filter(horario => horario.dia === dia);
        if (!horarios.length) continue;
        lista.append(elemento("dt", "", nome), elemento("dd", "", horarios.map(h => h.hora).join(" · ")));
    }
    if (!lista.children.length) lista.append(elemento("dd", "", "Horários a definir."));
    return lista;
}

function quadroHorarios(item) {
    const quadro = elemento("article", "grade-aulas-card");
    quadro.append(elemento("h2", "", item.nome), mostrarHorarios(item));
    return quadro;
}

function montarPagina(item, capa, video, previa = false) {
    const pagina = document.createDocumentFragment();
    const destaque = elemento("div", "modalidade-capa capa-jiu-mobile");
    if (capa) {
        const foto = elemento("img", "modalidade-foto");
        foto.src = capa;
        foto.alt = "";
        destaque.append(foto);
    }
    const secao = elemento("section", "modalidade-titulo");
    const titulo = elemento("div", "content");
    titulo.append(elemento(previa ? "h3" : "h1", "titulo-modalidade", item.nome));
    secao.append(titulo);
    destaque.append(secao);
    pagina.append(destaque);

    const sobre = elemento("section", "about1 modalidade-descricao");
    const linha = elemento("div", "row1");
    const texto = elemento("div", "content");
    texto.append(elemento("h3", "", `Sobre ${item.nome}`));
    for (const paragrafo of item.descricao.split(/\n\s*\n/)) {
        if (paragrafo.trim()) texto.append(elemento("p", "", paragrafo));
    }
    if (item.publico) texto.append(elemento("p", "", `Público: ${item.publico}`));
    if (item.instrutor) texto.append(elemento("p", "", `Instrutor: ${item.instrutor}`));
    linha.append(texto);
    sobre.append(linha);
    pagina.append(sobre);

    if (video) {
        const secaoVideo = elemento("section", "modalidade-video");
        const player = elemento("video", "video-sobre");
        player.src = video;
        player.controls = true;
        player.playsInline = true;
        player.preload = "metadata";
        secaoVideo.append(player);
        pagina.append(secaoVideo);
    }
    const secaoHorarios = elemento("section", "grade-aulas");
    secaoHorarios.append(elemento("h2", "titulo-secao", "Horários das aulas"), quadroHorarios(item));
    if (item.experimental && item.horarios.length && !previa) {
        secaoHorarios.append(link("Agendar aula experimental", `/agendamento.html?modalidade=${encodeURIComponent(item.nome)}`, "btn-smais"));
    }
    pagina.append(secaoHorarios);
    return pagina;
}

async function acessar(caminho = "", opcoes = {}, admin = false) {
    const headers = new Headers(opcoes.headers);
    if (admin) headers.set("Authorization", `Bearer ${sessionStorage.getItem("behrend_token")}`);
    const resposta = await fetch(api + caminho, { cache: "no-store", ...opcoes, headers });
    if (!resposta.ok) {
        const dados = await resposta.json().catch(() => null);
        throw new Error(typeof dados?.detail === "string" ? dados.detail : "Não foi possível concluir a operação.");
    }
    return resposta;
}

async function mostrarPaginaPublica() {
    const conteudo = document.getElementById("modalidade-conteudo");
    if (!conteudo) return;
    const status = document.getElementById("modalidade-estado");
    const slug = new URLSearchParams(location.search).get("modalidade") || location.pathname.split("/").pop();
    try {
        const resposta = await acessar(`/${encodeURIComponent(slug)}`);
        const item = await resposta.json();
        document.title = `${item.nome} — Behrend BJJ`;
        conteudo.append(montarPagina(item, item.capa && midia(item.slug, "capa"), item.video && midia(item.slug, "video")));
        conteudo.hidden = false;
        status.hidden = true;
    } catch (erro) {
        status.textContent = erro.message;
    }
}

const cartoesOriginais = { jiujitsuadulto: ".card-adulto", jiujitsuinfantil: ".card-infantil", nogi: ".card-nogi" };

function ocultarOriginais(excluidas) {
    const paginas = new Set(excluidas.map(chave => `${chave}.html`));
    for (const ancora of document.querySelectorAll("a[href]")) {
        if (ancora.origin === location.origin && paginas.has(ancora.pathname.split("/").pop())) ancora.remove();
    }
    for (const chave of excluidas) {
        if (cartoesOriginais[chave]) document.querySelectorAll(cartoesOriginais[chave]).forEach(cartao => cartao.remove());
    }
    if (servidorLocal && paginas.has(location.pathname.split("/").pop())) location.replace("/index.html");
}

async function carregarOriginaisExcluidas() {
    try {
        ocultarOriginais(await (await acessar("/originais/excluidas")).json());
        atualizarNomesOriginais(await (await acessar("/originais/nomes")).json());
    } catch {
        // Mantém as modalidades originais disponíveis quando a API local está desligada.
    }
}

function atualizarNomesOriginais(nomes) {
    for (const [chave, nome] of Object.entries(nomes)) {
        for (const ancora of document.querySelectorAll(".dropdown-menu a[href]")) {
            if (ancora.origin === location.origin && ancora.pathname.endsWith(`/${chave}.html`)) ancora.textContent = nome;
        }
        document.querySelector(`${cartoesOriginais[chave]} .price`)?.replaceChildren(nome);
    }
}

async function mostrarModalidadesNoSite() {
    const menus = document.querySelectorAll(".navbar .dropdown-menu");
    const grade = document.querySelector(".grade-aulas-turmas");
    const cartoes = document.querySelector("#menu.menu .box-container");
    if (!menus.length && !grade && !cartoes) return;
    try {
        const itens = await (await acessar()).json();
        for (const item of itens) {
            const href = pagina(item.slug);
            for (const menu of menus) menu.append(link(item.nome, href));
            if (grade && item.horarios.length) grade.append(quadroHorarios(item));
            if (cartoes) {
                const cartao = elemento("article", "box card-modalidade-site");
                if (item.capa) {
                    const foto = elemento("img", "modalidade-foto");
                    foto.src = midia(item.slug, "capa");
                    foto.alt = "";
                    cartao.append(foto);
                }
                cartao.append(elemento("h3", "", item.nome), link("Saiba mais", href, "btn-smais"));
                cartoes.append(cartao);
            }
        }
    } catch {
        // O menu das modalidades existentes continua disponível.
    }
}

function iniciarPainelModalidades() {
    const painel = document.getElementById("gestao-modalidades");
    if (!painel) return;
    const form = document.getElementById("form-modalidade");
    const escolha = document.getElementById("modalidade-cadastrada");
    const dia = document.getElementById("modalidade-dia");
    const hora = document.getElementById("modalidade-hora");
    const lista = document.getElementById("modalidade-horarios");
    const adicionar = document.getElementById("modalidade-adicionar-hora");
    const experimental = document.getElementById("modalidade-experimental");
    const prever = document.getElementById("modalidade-prever");
    const editar = document.getElementById("modalidade-editar");
    const camposAdicionais = document.getElementById("modalidade-campos-adicionais");
    const ajudaOriginal = document.getElementById("modalidade-original-ajuda");
    const rascunho = form.querySelector('[value="rascunho"]');
    const publicar = form.querySelector('[value="publicar"]');
    const excluir = document.getElementById("modalidade-excluir");
    const previa = document.getElementById("modalidade-previa");
    const estado = document.getElementById("modalidade-feedback");
    const botoes = [...form.querySelectorAll('[type="submit"]'), prever, excluir, adicionar, editar];
    let itens = [];
    let horarios = [];
    let urlsPrevia = [];
    let consulta = 0;
    let sessao;
    let carregando = false;

    dias.forEach((nome, i) => dia.add(new Option(nome, i)));

    function fecharPrevia() {
        consulta++;
        for (const url of urlsPrevia) URL.revokeObjectURL(url);
        urlsPrevia = [];
        previa.replaceChildren();
        previa.hidden = true;
    }

    function desenhar() {
        lista.replaceChildren();
        for (const h of horarios) {
            const li = elemento("li", "", `${dias[h.dia]} · ${h.hora} `);
            const botao = elemento("button", "btn-mini btn-delete", "Retirar");
            botao.type = "button";
            botao.addEventListener("click", () => {
                horarios = horarios.filter(item => item !== h);
                desenhar();
            });
            li.append(botao);
            lista.append(li);
        }
    }

    function preencher(editando = false) {
        form.reset();
        fecharPrevia();
        const item = itens.find(m => String(m.id) === escolha.value);
        form.hidden = Boolean(item && !editando);
        editar.hidden = !item || editando;
        camposAdicionais.hidden = Boolean(item?.original);
        ajudaOriginal.hidden = !item?.original;
        rascunho.hidden = prever.hidden = Boolean(item?.original);
        publicar.textContent = item?.publicada ? "Salvar alterações" : "Publicar";
        horarios = (item?.horarios ?? []).map(h => ({ ...h }));
        for (const nome of ["nome", "descricao", "instrutor", "publico"]) form.elements[nome].value = item?.[nome] ?? "";
        experimental.checked = item?.experimental ?? false;
        excluir.disabled = !item;
        rascunho.textContent = item?.publicada ? "Retirar do ar e salvar rascunho" : "Salvar rascunho";
        estado.replaceChildren();
        if (item?.publicada) estado.append("Publicada · ", link("Abrir página", item.original ? item.pagina : pagina(item.slug)));
        desenhar();
    }

    function atualizarLista(id = "") {
        escolha.replaceChildren(new Option("Nova modalidade", ""));
        for (const item of itens) escolha.add(new Option(`${item.nome} · ${item.publicada ? "publicada" : "rascunho"}`, item.id));
        escolha.value = String(id);
        preencher();
    }

    function atualizarSessao() {
        const token = sessionStorage.getItem("behrend_token");
        const usuario = JSON.parse(sessionStorage.getItem("behrend_user"));
        painel.hidden = !(token && usuario?.papel === "admin");
        if (sessao === token) return;
        sessao = token;
        painel.open = false;
        itens = [];
        atualizarLista();
    }

    async function executar(acao) {
        if (carregando) return;
        carregando = true;
        escolha.disabled = true;
        for (const botao of botoes) botao.disabled = true;
        try {
            await acao();
        } catch (erro) {
            estado.textContent = erro.message;
        } finally {
            carregando = false;
            escolha.disabled = false;
            for (const botao of botoes) botao.disabled = false;
            excluir.disabled = !escolha.value;
        }
    }

    painel.addEventListener("toggle", () => {
        if (!painel.open || painel.hidden) return;
        void executar(async () => {
            const token = sessao;
            const resultado = await (await acessar("/gestao", {}, true)).json();
            if (token !== sessao) return;
            itens = resultado;
            atualizarLista(escolha.value);
        });
    });
    escolha.addEventListener("change", () => preencher());
    editar.addEventListener("click", () => {
        preencher(true);
        form.elements.nome.focus();
    });
    adicionar.addEventListener("click", () => {
        if (!hora.value) return;
        const novo = { dia: Number(dia.value), hora: hora.value };
        if (horarios.some(h => h.dia === novo.dia && h.hora === novo.hora)) return;
        horarios.push(novo);
        horarios.sort((a, b) => a.dia - b.dia || a.hora.localeCompare(b.hora));
        hora.value = "";
        desenhar();
    });

    function obterDados(publicada = false) {
        const dados = new FormData(form);
        return { nome: dados.get("nome").trim(), descricao: dados.get("descricao").trim(),
            instrutor: dados.get("instrutor").trim(), publico: dados.get("publico").trim(),
            horarios, experimental: experimental.checked, publicada };
    }

    prever.addEventListener("click", () => {
        if (!form.reportValidity()) return;
        fecharPrevia();
        const atual = consulta;
        const dados = obterDados();
        const item = itens.find(m => String(m.id) === escolha.value);
        void executar(async () => {
            const arquivos = await Promise.all(["capa", "video"].map(async tipo => {
                const selecionado = form.elements[tipo].files[0];
                if (selecionado) return selecionado;
                if (!item?.[tipo]) return null;
                return (await acessar(`/gestao/${item.id}/midia/${tipo}`, {}, true)).blob();
            }));
            if (atual !== consulta) return;
            const fontes = arquivos.map(arquivo => arquivo ? URL.createObjectURL(arquivo) : "");
            urlsPrevia = fontes.filter(Boolean);
            previa.append(montarPagina(dados, ...fontes, true));
            previa.hidden = false;
            previa.scrollIntoView({ block: "start" });
        });
    });

    form.addEventListener("submit", evento => {
        evento.preventDefault();
        if (form.hidden) return;
        const id = escolha.value || "0";
        const selecionada = itens.find(m => String(m.id) === id);
        if (selecionada?.original) {
            const { nome, descricao } = obterDados();
            void executar(async () => {
                const token = sessao;
                const resposta = await acessar(`/originais/${id}`, {
                    method: "PUT", body: JSON.stringify({ nome, descricao }),
                    headers: { "Content-Type": "application/json" },
                }, true);
                const item = await resposta.json();
                if (token !== sessao) return;
                itens = itens.map(m => m.id === item.id ? item : m);
                atualizarLista(item.id);
                atualizarNomesOriginais({ [id]: item.nome });
                estado.prepend("Alterações salvas. ");
            });
            return;
        }
        const dados = new FormData(form);
        dados.set("dados", JSON.stringify(obterDados(evento.submitter?.value === "publicar")));
        for (const nome of ["nome", "descricao", "instrutor", "publico"]) dados.delete(nome);
        for (const tipo of ["capa", "video"]) if (!dados.get(tipo).size) dados.delete(tipo);
        void executar(async () => {
            const token = sessao;
            const item = await (await acessar(`/gestao/${id}`, { method: "PUT", body: dados }, true)).json();
            if (token !== sessao) return;
            itens = [...itens.filter(m => m.id !== item.id), item].sort((a, b) => a.nome.localeCompare(b.nome));
            atualizarLista(item.id);
            estado.prepend(item.publicada ? "Modalidade publicada. " : "Rascunho salvo.");
        });
    });

    excluir.addEventListener("click", () => {
        const id = escolha.value;
        if (!id || !window.confirm("Excluir esta modalidade e retirar seus horários do site?")) return;
        void executar(async () => {
            const token = sessao;
            const item = itens.find(m => String(m.id) === id);
            const rota = item?.original ? "/originais" : "/gestao";
            await acessar(`${rota}/${id}`, { method: "DELETE" }, true);
            if (token !== sessao) return;
            itens = itens.filter(item => String(item.id) !== id);
            atualizarLista();
            estado.textContent = "Modalidade excluída.";
            if (item?.original) {
                ocultarOriginais([id]);
                document.dispatchEvent(new Event("grade-site-alterada"));
            }
        });
    });

    document.addEventListener("painel-sessao", atualizarSessao);
    atualizarSessao();
}

void carregarOriginaisExcluidas();
void mostrarModalidadesNoSite();
void mostrarPaginaPublica();
iniciarPainelModalidades();
