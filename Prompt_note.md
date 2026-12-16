1. openrouter经常更新上线的模型列表,litellm也经常更新"model_prices_and_context_window.json"的文件内容. 因此在使用这些模型时,需要注意及时获取最新的模型信息和价格。
2. litellm的"model_prices_and_context_window.json"是托管在github上面的,下载地址是:" https://github.com/BerriAI/litellm/blob/main/model_prices_and_context_window.json ", 可以通过该链接获取litellm内建模型列表的最新信息,包括更新的模型价格和上下文窗口信息。
3. openrouter的更新模型列表的获取方式请参考技术指南文档页面:" https://openrouter.ai/docs/guides/overview/models "
4. 我的要求是获取最新的openrouter完整的所有模型列表信息,保存在本地文件夹,然后把文件内容的模型声明格式和信息格式修改成与litellm的"model_prices_and_context_window.json"格式一致,然后进行两个文件的合并.制作一个包含open router完整最新模型列表和litellm最新完整模型列表的综合文件。
5. 在软件界面中内建一键下载最新的openrouter模型列表和litellm的"model_prices_and_context_window.json"文件, 并保存到本地文件夹中。
6. 本工作文件夹中已经存在的一个过去老旧的相似功能的软件可以废弃了.请重新制作一个新软件.