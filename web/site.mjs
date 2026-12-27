/** What is special about this site. Everything else in web/ is shared, apart from src/home/. */
export default {
	name: 'Titrate',
	repo: 'invincible2511/titrate',
	base: '/titrate',
	description:
		'Exactly enough context. Tested AI skills that load only when a task needs them, for Claude Code, OpenCode and any MCP client.',
	/** Where version numbers come from: 'release' asks GitHub, 'changelog' reads CHANGELOG.md, null shows none. */
	version: 'release',
	edit: true,
	nav: [
		{ label: 'Get started', to: 'get-started/' },
		{ label: 'Guides', to: 'how-to/' },
		{ label: 'Reference', to: 'reference/' },
		{ label: 'Concepts', to: 'concepts/' },
		{ label: 'Download', to: 'download/' },
	],
	sidebar: [
		{ label: 'Get started', slug: 'get-started' },
		{ label: 'Download', slug: 'download' },
		{
			label: 'How-to guides',
			items: [
				{ label: 'All guides', slug: 'how-to' },
				{ label: 'Connect Claude Code', slug: 'how-to/connect-claude-code' },
				{ label: 'Connect other MCP tools', slug: 'how-to/connect-mcp-tools' },
				{ label: 'Choose skill packs', slug: 'how-to/choose-packs' },
				{ label: 'Share a setup with your team', slug: 'how-to/share-with-your-team' },
				{ label: 'Check your token costs', slug: 'how-to/check-costs' },
				{ label: 'Use memory', slug: 'how-to/use-memory' },
				{ label: 'Use agents', slug: 'how-to/use-agents' },
				{ label: 'Write your own skills and agents', slug: 'how-to/write-your-own' },
				{ label: 'Use the model ladder', slug: 'how-to/use-the-model-ladder' },
				{ label: 'Use the dashboard', slug: 'how-to/use-the-dashboard' },
				{ label: 'Work in several sessions', slug: 'how-to/work-in-several-sessions' },
				{ label: 'Keep heavy commands in check', slug: 'how-to/protect-your-machine' },
				{ label: 'Uninstall', slug: 'how-to/uninstall' },
				{ label: 'Report a wrong skill', slug: 'how-to/report-a-wrong-skill' },
			],
		},
		{
			label: 'Reference',
			items: [
				{ label: 'Overview', slug: 'reference' },
				{ label: 'Commands', slug: 'reference/cli' },
				{ label: 'Settings and files', slug: 'reference/configuration' },
				{ label: 'MCP tools', slug: 'reference/mcp-tools' },
				{ label: 'Supported tools and installs', slug: 'reference/support' },
			],
		},
		{
			label: 'Concepts',
			items: [
				{ label: 'Overview', slug: 'concepts' },
				{ label: 'How Burette picks a skill', slug: 'concepts/how-burette-works' },
				{ label: 'How accuracy is measured', slug: 'concepts/accuracy' },
				{ label: 'Token costs', slug: 'concepts/tokens' },
				{ label: 'Privacy and your data', slug: 'concepts/privacy-and-data' },
				{ label: 'Security model', slug: 'concepts/security-model' },
			],
		},
		{
			label: 'Project',
			collapsed: true,
			items: [
				{ label: 'Overview', slug: 'project' },
				{ label: 'Changelog', slug: 'project/changelog' },
				{ label: 'Contributing', slug: 'project/contributing' },
				{ label: 'Code of conduct', slug: 'project/code-of-conduct' },
				{ label: 'Security', slug: 'project/security' },
				{ label: 'Privacy policy', slug: 'project/privacy-policy' },
				{ label: 'Terms of use', slug: 'project/terms' },
				{ label: 'Professional disclaimer', slug: 'project/disclaimer' },
			],
		},
	],
};
