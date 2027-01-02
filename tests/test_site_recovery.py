import importlib.util,pathlib,unittest
spec=importlib.util.spec_from_file_location("r",pathlib.Path(__file__).parents[1]/"install"/"site-recovery.py")
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
a,b,c="core.service","relay.service","tunnel.service"
site={"version":1,"services":[{"unit":n} for n in (a,b,c)]}
def p(edges):return {"version":1,"edges":edges}
class Recovery(unittest.TestCase):
 def test_graph(self):
  units,parents,children=r.model(site,p([[a,b],[b,c]]))
  self.assertEqual(parents,{b:a,c:b});self.assertEqual(children[a],[b])
 def test_cycle(self):
  with self.assertRaisesRegex(ValueError,"PROFILE_CYCLE"):r.model(site,p([[a,b],[b,c],[c,a]]))
 def test_unknown_duplicate(self):
  for edges in ([[a,"other.service"]],[[a,b],[c,b]],[[a,a]]):
   with self.assertRaises(ValueError):r.model(site,p(edges))
 def test_broker_never_admitted(self):
  with self.assertRaises(ValueError):r.model({"version":1,"services":[{"unit":r.BROKER}]},p([]))
 def test_requisite_not_added_to_existing_bind(self):
  _,pa,ch=r.model(site,p([[a,b]]))
  s=r.render(b,pa,ch,{"BindsTo":a,"Requisite":""})
  self.assertNotIn("Requisite=",s);self.assertIn("PartOf="+a,s)
 def test_new_child_requisite(self):
  _,pa,ch=r.model(site,p([[a,b]]))
  s=r.render(b,pa,ch,{"BindsTo":"","Requisite":""})
  self.assertIn("Requisite="+a,s);self.assertIn("Restart=on-failure",s)
 def test_parent_wants(self):
  _,pa,ch=r.model(site,p([[a,b],[a,c]]))
  self.assertIn("Wants=relay.service tunnel.service",r.render(a,pa,ch,{"BindsTo":"","Requisite":""}))
 def test_existing_drift(self):
  with self.assertRaisesRegex(ValueError,"EXISTING_DEPENDENCY_DRIFT"):
   r.validate_existing([a,b],{b:a},{a:{"BindsTo":b,"Requisite":"","PartOf":""},b:{"BindsTo":"","Requisite":"","PartOf":""}})
if __name__=="__main__":unittest.main()
