"""Install Framehouse's original director recipes in the self-hosted canvas catalog."""
from canvas_accounts import call,admin_cookie
from providerhub import saved,save
from recipes import BUILTINS

def install():
    token=admin_cookie()
    registered=saved('canvas-studio-skills')
    for key,name,category,description,steps in BUILTINS:
        if key=='auto' or key in registered:continue
        instruction='\n'.join([description,'',*(str(i)+'. '+s for i,s in enumerate(steps,1))])
        result,_=call('/skills',{'skillName':name+' · Framehouse','description':description,'instruction':instruction,'tag':{'短剧漫剧':'drama','商业广告':'ecommerce'}.get(category,'creative'),'isPrivate':False,'markdownUrl':'','extraInfo':'Framehouse 导演工作流','showcaseMedia':[]},token)
        registered[key]=result['skill']['skillId'];save('canvas-studio-skills',registered)
    return registered

if __name__=='__main__':print('已发布工作流',len(install()))
